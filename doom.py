
# DOOM V13.1 - AUTOMATIC POSITION READER
# Shadow testing only. No automated trades.

import os
import re
import json
import time
import tempfile
import subprocess
import urllib.request

from pathlib import Path
from decimal import Decimal

VERSION = "DOOM V13.1"

BASE_URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    "doom-v13-stay-exit/doom.py"
)

os.environ["DOOM_SHADOW_MODE"] = "1"
os.environ["DOOM_V13_LIVE"] = "0"
os.environ["DOOM_UNIFIED_LIVE"] = "0"

SESSIONS = {}

ALIASES = {
    "WTI OIL": "WTI",
    "BRENT CRUDE OIL": "BRENT",
    "NATURAL GAS": "NATGAS",
    "BITCOIN": "BTC",
    "ETHEREUM": "ETH",
    "SOLANA": "SOL",
    "DOGECOIN": "DOGE"
}


def log(event, **data):
    print(
        VERSION,
        event,
        json.dumps(data, default=str),
        flush=True
    )


def parse_picks(text):

    heading = re.search(
        r"Your\s+picks", text, re.I
    )

    if not heading:
        return None

    text = text[heading.end():]

    count = re.search(
        r"(\d{1,2})\s+market\s+combo",
        text, re.I
    )

    total = int(count.group(1)) if count else None

    if count:
        text = text[:count.start()]

    headers = list(re.finditer(
        r"(?im)^\s*([A-Z][A-Z0-9 /]{1,30}?)"
        r"\s+15\s*min\b",
        text
    ))

    legs = {}

    for i, header in enumerate(headers):

        end = (
            headers[i + 1].start()
            if i + 1 < len(headers)
            else len(text)
        )

        block = text[header.end():end]

        target = re.search(
            r"(?i)(?:(No|Yes)\s*[·•.:|-]?\s*)?"
            r"Target\s+Price\s*:\s*\$?\s*"
            r"(\d[\d,]*(?:\.\d+)?)",
            block
        )

        if not target:
            continue

        asset = " ".join(
            header.group(1).upper().split()
        )

        asset = ALIASES.get(
            asset,
            asset.replace("/", "").replace(" ", "")
        )

        strike = target.group(2).replace(",", "")

        side = (
            "no"
            if (target.group(1) or "").lower() == "no"
            else "yes"
        )

        percentages = re.findall(
            r"(\d+(?:\.\d+)?)\s*%",
            block[target.end():]
        )

        percentage = (
            float(percentages[0])
            if len(percentages) == 1
            else None
        )

        if percentage is not None:
            if not 0 <= percentage <= 100:
                percentage = None

        row = {
            "asset": asset,
            "side": side,
            "strike": strike,
            "percentage": percentage
        }

        if asset in legs:
            if (
                legs[asset]["side"] != side
                or Decimal(legs[asset]["strike"])
                != Decimal(strike)
            ):
                return None

        legs[asset] = row

    return {
        "total": total,
        "legs": legs
    }


def read_image(path):

    results = []

    for mode in ("6", "11", "3"):

        try:
            output = subprocess.run(
                [
                    "tesseract",
                    str(path),
                    "stdout",
                    "--psm",
                    mode
                ],
                capture_output=True,
                text=True,
                timeout=12,
                check=True
            )

            parsed = parse_picks(output.stdout)

            if parsed:
                results.append(parsed)

        except Exception as exc:
            log("OCR ERROR", error=type(exc).__name__)

    if not results:
        return None

    totals = {
        row["total"]
        for row in results
        if row["total"] is not None
    }

    total = (
        next(iter(totals))
        if len(totals) == 1
        else None
    )

    candidates = {}

    for result in results:
        for asset, row in result["legs"].items():
            candidates.setdefault(asset, []).append(row)

    verified = {}

    for asset, rows in candidates.items():

        signatures = {
            (row["side"], Decimal(row["strike"]))
            for row in rows
        }

        if len(rows) < 2 or len(signatures) != 1:
            continue

        row = dict(rows[0])

        values = {
            item["percentage"]
            for item in rows
            if item["percentage"] is not None
        }

        row["percentage"] = (
            next(iter(values))
            if len(values) == 1
            else None
        )

        verified[asset] = row

    return {
        "total": total,
        "legs": verified
    }


def collect(chat, result):

    now = time.time()
    old = SESSIONS.get(chat)

    incoming = result["legs"]
    total = result["total"]

    reuse = False

    if (
        old
        and now - old["created"] <= 45
        and total is not None
        and old["total"] == total
    ):

        overlap = set(old["legs"]) & set(incoming)

        reuse = bool(overlap)

        for asset in overlap:

            a = old["legs"][asset]
            b = incoming[asset]

            if (
                a["side"] != b["side"]
                or Decimal(a["strike"])
                != Decimal(b["strike"])
            ):
                reuse = False
                break

    if not reuse:

        old = {
            "created": now,
            "total": total,
            "legs": {}
        }

    old["legs"].update(incoming)

    if total and len(old["legs"]) > total:
        old["legs"] = dict(incoming)

    SESSIONS[chat] = old

    return old


def report(engine, chat, session):

    total = session["total"]
    legs = session["legs"]

    ranked = sorted(
        legs.values(),
        key=lambda row: (
            row["percentage"]
            if row["percentage"] is not None
            else 101
        )
    )

    lines = [
        "DOOM V13.1 | POSITION READER",
        "",
        f"Recognized: {len(legs)}/{total or '?'}",
        ""
    ]

    if (
        ranked
        and ranked[0]["percentage"] is not None
        and ranked[0]["percentage"] <= 20
    ):
        lines.append("SCREENSHOT RISK WARNING")
    else:
        lines.append("UNVERIFIED")

    lines.append("")
    lines.append("WEAKEST VISIBLE LEGS")

    for row in ranked[:5]:

        side = "UP" if row["side"] == "yes" else "DOWN"

        pct = (
            f"{row['percentage']:g}%"
            if row["percentage"] is not None
            else "Unknown"
        )

        lines.append(
            f"{row['asset']} {side} | {pct}"
        )

    if total and len(legs) < total:
        lines.append(
            f"Missing legs: {total - len(legs)}"
        )

    lines.extend([
        "",
        "Screenshot freshness: UNVERIFIED",
        "Cash-out: UNVERIFIED",
        "Displayed prices are not verified probabilities.",
        "No automated trades."
    ])

    engine["send"](chat, "\n".join(lines))


def match_position(engine, session):

    total = session["total"]
    selected = session["legs"]

    if (
        total is None
        or not 2 <= total <= 21
        or len(selected) != total
    ):
        return None

    matched = []
    expiries = set()

    for asset, leg in selected.items():

        data = engine["kalshi"](
            "/markets",
            {
                "series_ticker": "KX" + asset + "15M",
                "status": "open",
                "limit": 100
            }
        )

        if data.get("cursor"):
            return None

        strike = Decimal(leg["strike"])

        tolerance = (
            Decimal("0.5")
            * Decimal(10) ** strike.as_tuple().exponent
        )

        candidates = []

        for market in data.get("markets", []):

            ticker = market.get("ticker", "")

            if engine["asset_of"](ticker) != asset:
                continue

            if not engine["active_market"](market):
                continue

            if market.get("cap_strike") is not None:
                continue

            try:
                actual = Decimal(
                    str(market["floor_strike"])
                )
            except Exception:
                continue

            if abs(actual - strike) > tolerance:
                continue

            expiry = engine["epoch"](
                market.get("close_time")
            )

            if expiry is None:
                continue

            if not 0 < expiry - time.time() <= 900:
                continue

            candidates.append((ticker, expiry))

        if len(candidates) != 1:
            return None

        ticker, expiry = candidates[0]

        expiries.add(expiry)

        matched.append({
            "ticker": ticker,
            "side": leg["side"]
        })

    if len(expiries) != 1:
        return None

    expiry = next(iter(expiries))

    if expiry - time.time() < 20:
        return None

    return {
        "legs": matched,
        "expiry": expiry
    }


def register(engine, base, chat, session):

    result = match_position(engine, session)

    if not result:

        engine["send"](
            chat,
            "UNVERIFIED | Live contract matching failed."
        )

        return

    with base["LOCK"]:

        if chat in base["POSITIONS"]:

            engine["send"](
                chat,
                "Existing Guardian position retained."
            )

            return

        base["POSITIONS"][chat] = {
            "ticker": None,
            "legs": result["legs"],
            "expiry": result["expiry"],
            "previous": {},
            "cursor": 0,
            "last_alert": 0,
            "last_signal": "",
            "registered": time.time()
        }

        base["save_positions"]()

    engine["send"](
        chat,
        "DOOM V13.1 | GUARDIAN ACTIVE\n"
        f"Monitoring {len(result['legs'])} selections.\n"
        "Screenshot freshness and ownership unverified.\n"
        "Cash-out unavailable."
    )


def install(engine, base):

    original = base["process_image"]

    def process(engine, legacy, message):

        chat = str(message["chat"]["id"])

        photos = message.get("photo", [])

        file_id = (
            photos[-1]["file_id"]
            if photos
            else message.get("document", {}).get("file_id")
        )

        if not file_id:
            return

        with tempfile.TemporaryDirectory() as folder:

            path = Path(folder) / "position.jpg"

            engine["download_image"](file_id, path)

            result = read_image(path)

        if result is None:
            return original(engine, legacy, message)

        session = collect(chat, result)

        report(engine, chat, session)

        if (
            session["total"]
            and len(session["legs"]) == session["total"]
        ):

            try:
                register(engine, base, chat, session)

            except Exception as exc:

                log(
                    "REGISTRATION ERROR",
                    error=type(exc).__name__
                )

                engine["send"](
                    chat,
                    "UNVERIFIED | Market data unavailable."
                )

    base["process_image"] = process

    log(
        "POSITION READER INSTALLED",
        shadow=True,
        trading=False
    )


def self_test():

    sample = """
    Your picks
    XRP 15 min
    Target Price: $0.7736 94%
    BTC 15 min
    Target Price: $47,158.51 88%
    HYPE 15 min
    No · Target Price: $59.7324 0.6%
    NEAR 15 min
    No · Target Price: $2.5753 98%
    SOL 15 min
    No · Target Price: $57.5110 95%
    ZEC 15 min
    Target Price: $719.3344 65%
    9 MARKET COMBO
    """

    result = parse_picks(sample)

    assert result["total"] == 9
    assert len(result["legs"]) == 6
    assert result["legs"]["HYPE"]["side"] == "no"
    assert result["legs"]["HYPE"]["percentage"] == 0.6
    assert result["legs"]["BTC"]["side"] == "yes"

    log("POSITION PARSER SELF TEST PASSED")


def main():

    self_test()

    with urllib.request.urlopen(
        BASE_URL,
        timeout=40
    ) as response:

        source = response.read().decode("utf-8")

    base = {
        "__name__": "doom_v13_base",
        "__file__": "/app/doom.py"
    }

    exec(
        compile(source, "doom_v13_base.py", "exec"),
        base
    )

    original_install = base["install_guardian"]

    def upgraded_install(engine, legacy):

        engine = original_install(engine, legacy)

        install(engine, base)

        return engine

    base["install_guardian"] = upgraded_install

    log("STARTUP", shadow=True, trading=False)

    base["main"]()


if __name__ == "__main__":
    main()
