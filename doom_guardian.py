import json
import math
import os
import sqlite3
import time

from datetime import datetime
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from doom_history import (
    PAIRS,
    historical_candles,
    probability_model
)

BASE = "https://api.elections.kalshi.com/trade-api/v2"

DB = os.getenv(
    "DOOM_GUARDIAN_DB",
    "doom_guardian.db"
)


def request_json(url, provider=None, params=None):
    if params:
        url += "?" + urlencode(params)

    req = Request(
        url,
        headers={"User-Agent": "DOOM-Guardian/1.0"}
    )

    with urlopen(req, timeout=10) as response:
        return json.load(response)


def market(ticker):
    m = request_json(
        BASE + "/markets/" + quote(ticker, safe="")
    )["market"]

    if m["ticker"] != ticker:
        raise ValueError("Contract mismatch")

    return m


def database():
    db = sqlite3.connect(DB, timeout=10)

    db.execute(
        "CREATE TABLE IF NOT EXISTS positions "
        "(chat TEXT PRIMARY KEY, legs TEXT NOT NULL)"
    )

    return db


def expiry(m):
    return datetime.fromisoformat(
        m["close_time"].replace("Z", "+00:00")
    ).timestamp()


def save_position(chat_id, legs):
    clean = []

    for leg in legs:
        asset = str(leg["asset"]).upper()
        ticker = str(leg["ticker"]).upper()
        side = str(leg["side"]).lower()

        side = {
            "up": "yes",
            "down": "no"
        }.get(side, side)

        if (
            asset not in PAIRS
            or side not in ("yes", "no")
            or not ticker.startswith(
                "KX" + asset + "15M-"
            )
        ):
            raise ValueError("Unsupported contract")

        clean.append({
            "asset": asset,
            "ticker": ticker,
            "side": side
        })

    if not 1 <= len(clean) <= 6:
        raise ValueError("Select 1-6 contracts")

    if len({x["ticker"] for x in clean}) != len(clean):
        raise ValueError("Duplicate contracts")

    for leg in clean:
        m = market(leg["ticker"])

        if (
            m["status"] != "active"
            or expiry(m) <= time.time()
        ):
            raise ValueError("Contract not active")

        time.sleep(1.2)

    db = database()

    try:
        with db:
            db.execute(
                "INSERT OR REPLACE INTO positions "
                "VALUES (?,?)",
                (str(chat_id), json.dumps(clean))
            )
    finally:
        db.close()

    return clean


def load_position(chat_id):
    db = database()

    try:
        row = db.execute(
            "SELECT legs FROM positions WHERE chat=?",
            (str(chat_id),)
        ).fetchone()

        return json.loads(row[0]) if row else []

    finally:
        db.close()


def clear_position(chat_id):
    db = database()

    try:
        with db:
            db.execute(
                "DELETE FROM positions WHERE chat=?",
                (str(chat_id),)
            )
    finally:
        db.close()


def inspect_leg(leg):
    m = market(leg["ticker"])

    if m.get("result") in ("yes", "no"):
        return dict(
            leg,
            state="SETTLED",
            won=m["result"] == leg["side"]
        )

    if expiry(m) <= time.time():
        return dict(
            leg,
            state="AWAITING SETTLEMENT"
        )

    if m["status"] != "active":
        raise ValueError("Market inactive")

    history = historical_candles(
        {"request_json": request_json},
        leg["asset"]
    )

    time.sleep(1.2)

    data = request_json(
        "https://api.kraken.com/0/public/Ticker",
        params={"pair": PAIRS[leg["asset"]]}
    )

    if data.get("error"):
        raise ValueError("Price feed error")

    price = float(
        next(iter(data["result"].values()))["c"][0]
    )

    m = market(leg["ticker"])

    seconds = expiry(m) - time.time()

    if seconds <= 0:
        return dict(
            leg,
            state="AWAITING SETTLEMENT"
        )

    if m["status"] != "active":
        raise ValueError("Market inactive")

    strike = float(m["floor_strike"])
    bid = float(m["yes_bid_dollars"])
    ask = float(m["yes_ask_dollars"])

    if not 0 <= bid <= ask <= 1:
        raise ValueError("Invalid quote")

    model = probability_model(
        history, price, strike, seconds
    )

    sign = 1 if leg["side"] == "yes" else -1

    vol = model["volatility"]

    z = (
        sign * math.log(price / strike)
        / (vol * math.sqrt(seconds / 60))
    )

    m1 = sign * model["momentum_1m"]
    m5 = sign * model["momentum_5m"]

    reversal = (
        m1 < -vol
        and m5 > 0
        and sign * model["acceleration"] < -1
    )

    if reversal:
        state = "REVERSAL WARNING"

    elif z < -0.7:
        state = "AT RISK"

    elif sign * model["live_change"] < -vol:
        state = "MOMENTUM WARNING"

    elif z > 0.7 and m1 >= -vol:
        state = "FAVORABLE"

    else:
        state = "UNCERTAIN"

    return dict(
        leg,
        state=state,
        price=price,
        strike=strike,
        seconds=seconds,
        exit_bid=bid if sign == 1 else 1 - ask,
        z=z,
        regime=model["regime"]
    )


def assess(rows):
    if not rows:
        return "NO ACTIVE POSITION"

    if any(
        r["state"] == "SETTLED" and not r["won"]
        for r in rows
    ):
        return "LEG LOST"

    if all(r["state"] == "SETTLED" for r in rows):
        return "ALL LEGS WON"

    if any(
        r["state"] in (
            "AT RISK",
            "REVERSAL WARNING",
            "MOMENTUM WARNING"
        )
        for r in rows
    ):
        return "RISK WARNING"

    if all(
        r["state"] == "FAVORABLE"
        or (r["state"] == "SETTLED" and r["won"])
        for r in rows
    ):
        return "FAVORABLE"

    return "UNCERTAIN"


def inspect_position(chat_id):
    rows = []

    for leg in load_position(chat_id):
        try:
            rows.append(inspect_leg(leg))

        except Exception as exc:
            rows.append(dict(
                leg,
                state="DATA UNAVAILABLE",
                error=type(exc).__name__
            ))

        time.sleep(1.2)

    return {
        "state": assess(rows),
        "legs": rows
    }


def format_position(snapshot):
    lines = [
        "DOOM GUARDIAN | " + snapshot["state"],
        ""
    ]

    for row in snapshot["legs"]:
        direction = (
            "UP" if row["side"] == "yes"
            else "DOWN"
        )

        lines.append(
            f'{row["asset"]} {direction}: '
            f'{row["state"]}'
        )

        if "exit_bid" in row:
            lines.extend([
                f'Price: {row["price"]}',
                f'Strike: {row["strike"]}',
                f'Time left: {row["seconds"]:.0f}s',
                f'Indicative bid: {row["exit_bid"]:.1%}',
                f'Regime: {row["regime"]}'
            ])

        lines.append("")

    lines.extend([
        "Experimental risk signals.",
        "Combo exit quote not verified.",
        "No automated trades."
    ])

    return "\n".join(lines)
