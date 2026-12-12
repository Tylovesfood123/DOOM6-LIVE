
# ==================================================
# DOOM V11 - COMBO GUARDIAN
# PHASE 1 | READ ONLY | SHADOW ONLY
# ==================================================

import os
import re
import json
import time
import math
import urllib.request
import urllib.parse
import urllib.error
import email.utils

from pathlib import Path
from datetime import datetime, timezone

os.environ["DOOM_SHADOW_MODE"] = "1"

API = "https://external-api.kalshi.com/trade-api/v2"

STATE_DIR = Path("/app/data/v11-guardian")
STATE_DIR.mkdir(parents=True, exist_ok=True)

STATE_FILE = STATE_DIR / "guardian.json"

INTERVAL = 30
MIN_REQUEST_INTERVAL = 2
REQUEST_BUDGET = 6
MAX_LEGS = 50
MAX_QUOTE_AGE = 30

LAST_REQUEST = 0.0
REQUEST_COUNT = 0


def utc():

    return datetime.now(
        timezone.utc
    ).isoformat()


def load_state():

    try:

        data = json.loads(
            STATE_FILE.read_text()
        )

        if isinstance(data, dict):
            return data

    except Exception:
        pass

    return {}


STATE = load_state()


def save_state():

    temp = STATE_FILE.with_suffix(".tmp")

    temp.write_text(
        json.dumps(STATE, indent=2)
    )

    os.replace(temp, STATE_FILE)


def number(value):

    try:

        result = float(value)

        if math.isfinite(result):
            return result

    except (TypeError, ValueError):
        pass

    return None


def timestamp(value):

    try:

        dt = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if dt.tzinfo is None:
            return None

        return dt.timestamp()

    except Exception:
        return None


def ticker(value):

    value = str(value).strip()

    if not re.fullmatch(
        r"[A-Za-z0-9_.-]{1,300}",
        value
    ):

        raise ValueError(
            "Invalid market ticker"
        )

    return value


def cooling():

    return time.time() < float(
        STATE.get("cooldown_until", 0)
    )


def cooldown(headers):

    delay = 120

    retry = headers.get("Retry-After")

    if retry:

        try:
            delay = max(delay, float(retry))

        except Exception:

            try:

                dt = (
                    email.utils
                    .parsedate_to_datetime(retry)
                )

                delay = max(
                    delay,
                    dt.timestamp() - time.time()
                )

            except Exception:
                pass

    STATE["cooldown_until"] = (
        time.time() + delay
    )

    save_state()

    print(
        "V11 API cooldown:",
        round(delay),
        "seconds",
        flush=True
    )


def get_market(market_ticker):

    global LAST_REQUEST
    global REQUEST_COUNT

    if cooling():
        raise RuntimeError("API cooldown active")

    if REQUEST_COUNT >= REQUEST_BUDGET:
        raise RuntimeError("Request budget reached")

    market_ticker = ticker(market_ticker)

    delay = max(
        0,
        MIN_REQUEST_INTERVAL -
        (time.monotonic() - LAST_REQUEST)
    )

    if delay:
        time.sleep(delay)

    REQUEST_COUNT += 1
    LAST_REQUEST = time.monotonic()

    url = (
        API + "/markets/" +
        urllib.parse.quote(
            market_ticker,
            safe=""
        )
    )

    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "User-Agent": "DOOM-V11-Guardian"
        }
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=8
        ) as response:

            data = json.load(response)

    except urllib.error.HTTPError as exc:

        if exc.code == 429:
            cooldown(exc.headers)

        raise RuntimeError(
            "Kalshi HTTP " + str(exc.code)
        )

    market = data.get("market")

    if not isinstance(market, dict):
        raise ValueError("Market unavailable")

    if market.get("ticker") != market_ticker:
        raise ValueError("Ticker mismatch")

    return market


def register_combo(combo_ticker):

    market = get_market(combo_ticker)

    raw_legs = market.get(
        "mve_selected_legs"
    )

    if not isinstance(raw_legs, list):

        raise ValueError(
            "Combo leg metadata unavailable"
        )

    if not 2 <= len(raw_legs) <= MAX_LEGS:

        raise ValueError(
            "Unsupported combo leg count"
        )

    legs = []
    seen = set()

    for item in raw_legs:

        leg_ticker = ticker(
            item["market_ticker"]
        )

        side = str(
            item.get("side", "")
        ).lower()

        if side not in ("yes", "no"):

            raise ValueError(
                "Invalid selected side"
            )

        if leg_ticker in seen:

            raise ValueError(
                "Duplicate market leg"
            )

        seen.add(leg_ticker)

        legs.append({
            "ticker": leg_ticker,
            "side": side
        })

    STATE["combo"] = {
        "ticker": combo_ticker,
        "registered": utc(),
        "legs": legs
    }

    STATE["cursor"] = 0
    STATE["observations"] = {}

    save_state()

    print(
        "V11 combo registered:",
        combo_ticker,
        "legs:",
        len(legs),
        flush=True
    )


def quote(market, side, kind):

    value = number(
        market.get(
            side + "_" + kind + "_dollars"
        )
    )

    if value is None:

        legacy = number(
            market.get(
                side + "_" + kind
            )
        )

        if legacy is not None:
            value = legacy / 100

    if value is None:
        return None

    if not 0 <= value <= 1:
        return None

    return value


def observe_leg(leg):

    market = get_market(
        leg["ticker"]
    )

    side = leg["side"]

    bid = quote(market, side, "bid")
    ask = quote(market, side, "ask")

    close = timestamp(
        market.get("close_time")
    )

    previous = STATE.get(
        "observations", {}
    ).get(leg["ticker"], {})

    previous_bid = number(
        previous.get("bid")
    )

    previous_age = (
        time.time() -
        previous.get("observed_at", 0)
    )

    change = None

    if (
        bid is not None
        and previous_bid is not None
        and 0 <= previous_age <= 180
    ):

        change = bid - previous_bid

    status = str(
        market.get("status", "")
    ).lower()

    result = str(
        market.get("result", "")
    ).lower()

    risk = "UNVERIFIED"

    if result in ("yes", "no"):

        risk = (
            "SETTLED WIN"
            if result == side
            else "SETTLED LOSS"
        )

    elif (
        close is None
        or close <= time.time()
        or status not in ("active", "open")
    ):

        risk = "CLOSED OR UNVERIFIED"

    elif bid is None or ask is None:

        risk = "QUOTE UNAVAILABLE"

    elif bid > ask:

        risk = "INCONSISTENT QUOTE"

    elif bid == 0:

        risk = "NO POSITIVE BID"

    elif change is not None and change <= -0.10:

        risk = "SHARP BID DECLINE"

    elif bid <= 0.20:

        risk = "LOW SELECTED-SIDE BID"

    elif change is not None and change <= -0.05:

        risk = "BID WEAKENING"

    else:

        risk = "NO QUOTE WARNING"

    return {
        "ticker": leg["ticker"],
        "title": market.get("title"),
        "side": side,
        "bid": bid,
        "ask": ask,
        "bid_change": change,
        "floor_strike": market.get(
            "floor_strike"
        ),
        "cap_strike": market.get(
            "cap_strike"
        ),
        "close_time": market.get(
            "close_time"
        ),
        "status": status,
        "result": result,
        "risk": risk,
        "observed_at": time.time()
    }


def scan_combo():

    combo = STATE["combo"]

    legs = combo["legs"]

    observations = STATE.setdefault(
        "observations", {}
    )

    cursor = int(
        STATE.get("cursor", 0)
    ) % len(legs)

    visited = 0

    while (
        REQUEST_COUNT < REQUEST_BUDGET
        and visited < len(legs)
        and not cooling()
    ):

        index = (
            cursor + visited
        ) % len(legs)

        leg = legs[index]

        try:

            record = observe_leg(leg)

            observations[
                leg["ticker"]
            ] = record

            print(
                "V11 LEG:",
                json.dumps(record),
                flush=True
            )

        except Exception as exc:

            observations[
                leg["ticker"]
            ] = {
                "ticker": leg["ticker"],
                "side": leg["side"],
                "risk": "DATA UNAVAILABLE",
                "error": str(exc),
                "observed_at": time.time()
            }

            print(
                "V11 LEG ERROR:",
                leg["ticker"],
                str(exc),
                flush=True
            )

        visited += 1

    STATE["cursor"] = (
        cursor + visited
    ) % len(legs)

    save_state()


def report():

    combo = STATE.get("combo", {})
    legs = combo.get("legs", [])

    observations = STATE.get(
        "observations", {}
    )

    fresh = 0
    stale = 0
    missing = 0
    warnings = []

    for leg in legs:

        data = observations.get(
            leg["ticker"]
        )

        if not data:

            missing += 1
            continue

        age = (
            time.time() -
            data.get("observed_at", 0)
        )

        if not 0 <= age <= MAX_QUOTE_AGE:

            stale += 1
            continue

        if (
            data.get("bid") is None
            or data.get("ask") is None
        ):

            missing += 1
            continue

        fresh += 1

        if data.get("risk") != "NO QUOTE WARNING":

            warnings.append({
                "ticker": leg["ticker"],
                "side": leg["side"],
                "risk": data.get("risk"),
                "bid": data.get("bid"),
                "age_seconds": round(age, 1)
            })

    summary = {
        "time": utc(),
        "combo": combo.get("ticker"),
        "total_legs": len(legs),
        "recent_quote_snapshots": fresh,
        "stale": stale,
        "missing": missing,
        "warnings": warnings,
        "requests": REQUEST_COUNT,
        "cooldown": cooling(),
        "coverage_complete": (
            bool(legs)
            and fresh == len(legs)
        ),
        "cashout": "NOT VERIFIED",
        "joint_probability": "NOT ESTIMATED",
        "mode": "SHADOW READ ONLY"
    }

    print(
        "V11 COMBO SUMMARY:",
        json.dumps(summary),
        flush=True
    )


def main():

    global REQUEST_COUNT

    print(
        "DOOM V11 | COMBO GUARDIAN",
        flush=True
    )

    print(
        "SHADOW ONLY | NO TRADING",
        flush=True
    )

    configured = os.environ.get(
        "DOOM_COMBO_TICKER", ""
    ).strip()

    if not configured:

        print(
            "Awaiting DOOM_COMBO_TICKER",
            flush=True
        )

    while True:

        start = time.monotonic()

        REQUEST_COUNT = 0

        try:

            if configured and not cooling():

                current = STATE.get(
                    "combo", {}
                ).get("ticker")

                if current != configured:

                    register_combo(
                        ticker(configured)
                    )

                scan_combo()

            report()

        except Exception as exc:

            print(
                "V11 WORKER ERROR:",
                str(exc),
                flush=True
            )

        elapsed = time.monotonic() - start

        time.sleep(
            max(1, INTERVAL - elapsed)
        )


if __name__ == "__main__":
    main()
