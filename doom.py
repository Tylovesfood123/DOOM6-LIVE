
import os
import time
import math
import tempfile
import urllib.request

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from PIL import Image

from doom_review_ocr import read_review

VERSION = "DOOM DECISION ENGINE V1"

LIVE = (
    os.getenv("DOOM_BETA_LIVE") == "1"
    and os.getenv("DOOM_SHADOW_MODE") == "0"
)

os.environ["DOOM_SHADOW_MODE"] = (
    "0" if LIVE else "1"
)

os.environ["DOOM_UNIFIED_LIVE"] = (
    "1" if LIVE else "0"
)

os.environ["DOOM_V13_LIVE"] = (
    "1" if LIVE else "0"
)

ROOT = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

UNIFIED = (
    "46fa5f95f773326585a9360afe6d51e425fde939"
)

GUARDIAN = "doom-v13-stay-exit"

ET = ZoneInfo("America/New_York")

MIN_SECONDS = 45
MAX_SECONDS = 900
MAX_PRICE_AGE = 20
MIN_LIQUIDITY = 1


def log(*args):

    print(VERSION, *args, flush=True)


def load_module(ref, name):

    for delay in (0, 1, 3):

        if delay:
            time.sleep(delay)

        try:

            with urllib.request.urlopen(
                ROOT + ref + "/doom.py",
                timeout=40
            ) as response:

                source = response.read().decode(
                    "utf-8"
                )

            namespace = {
                "__name__": name,
                "__file__": "/app/doom.py"
            }

            exec(
                compile(
                    source,
                    name + ".py",
                    "exec"
                ),
                namespace
            )

            return namespace

        except Exception as exc:

            log(
                "MODULE ERROR",
                name,
                type(exc).__name__
            )

    raise RuntimeError(
        "Module unavailable: " + name
    )


def send(engine, chat, message):

    try:

        engine["send"](chat, message)

    except Exception as exc:

        log(
            "SEND ERROR",
            type(exc).__name__
        )


def download(engine, file_id, path):

    for delay in (0, 1, 3):

        if delay:
            time.sleep(delay)

        try:

            path.unlink(missing_ok=True)

            engine["download_image"](
                file_id,
                path
            )

            with Image.open(path) as image:
                image.verify()

            return True

        except Exception as exc:

            log(
                "DOWNLOAD ERROR",
                type(exc).__name__
            )

    return False


def number(value):

    try:

        result = float(value)

        if math.isfinite(result):
            return result

    except (TypeError, ValueError):
        pass

    return None


def expiry_label(stamp):

    return datetime.fromtimestamp(
        stamp,
        ET
    ).strftime(
        "%I:%M %p ET"
    ).lstrip("0")


def normalize_expiry(value):

    return " ".join(
        str(value or "").upper().split()
    ).lstrip("0")


def find_contract(engine, row):

    asset = row["asset"]

    displayed_expiry = normalize_expiry(
        row.get("expiry")
    )

    if not displayed_expiry:

        return None, "Expiry unreadable"

    if row.get("pending"):

        return None, "Target pending"

    data = engine["kalshi"](
        "/markets",
        {
            "series_ticker": (
                "KX" + asset + "15M"
            ),
            "status": "open",
            "limit": 100
        }
    )

    if data.get("cursor"):

        return None, "Incomplete market search"

    matches = []

    for market in data.get("markets", []):

        ticker = market.get("ticker", "")

        if engine["asset_of"](ticker) != asset:
            continue

        if not engine["active_market"](market):
            continue

        strike = number(
            market.get("floor_strike")
        )

        if strike is None or strike <= 0:
            continue

        if market.get("cap_strike") is not None:
            continue

        close = engine["epoch"](
            market.get("close_time")
        )

        if close is None:
            continue

        remaining = close - time.time()

        if not MIN_SECONDS <= remaining <= MAX_SECONDS:
            continue

        if normalize_expiry(
            expiry_label(close)
        ) != displayed_expiry:

            continue

        matches.append(market)

    if len(matches) != 1:

        return None, "Contract not uniquely identified"

    market = matches[0]

    screenshot_strike = number(
        row.get("strike")
    )

    exchange_strike = number(
        market.get("floor_strike")
    )

    if screenshot_strike is None:

        return None, "Screenshot target unreadable"

    tolerance = max(
        0.00000001,
        abs(exchange_strike) * 0.000000001
    )

    if abs(
        screenshot_strike - exchange_strike
    ) > tolerance:

        log(
            "TARGET MISMATCH",
            asset,
            screenshot_strike,
            exchange_strike
        )

        return None, (
            "Screenshot target mismatch. "
            f"Exchange target ${exchange_strike:g}"
        )

    return market, None


def inspect_book(engine, ticker, side):

    book = engine["orderbook"](ticker)

    levels = book.get("levels", {})

    opposite = (
        "no" if side == "yes" else "yes"
    )

    bids = levels.get(side, [])
    opposite_bids = levels.get(opposite, [])

    if not bids or not opposite_bids:

        return None

    bid = number(bids[0][0])

    opposite_bid = number(
        opposite_bids[0][0]
    )

    size = number(
        opposite_bids[0][1]
    )

    if (
        bid is None
        or opposite_bid is None
        or size is None
    ):

        return None

    ask = round(
        1 - opposite_bid,
        6
    )

    if not 0 < bid <= ask < 1:
        return None

    if size < MIN_LIQUIDITY:
        return None

    return {
        "bid": bid,
        "ask": ask,
        "size": size,
        "spread": ask - bid
    }


def skip(asset, reason):

    return (
        f"🟡 {asset} | SKIP\n"
        f"{reason}"
    )


def analyze_contract(engine, row):

    asset = row["asset"]

    market, reason = find_contract(
        engine,
        row
    )

    if market is None:

        return skip(asset, reason)

    ticker = market["ticker"]

    engine["fetch_price"](asset)

    refreshed = engine["batch_markets"](
        [ticker]
    ).get(ticker)

    if not refreshed:

        return skip(
            asset,
            "Live market refresh failed"
        )

    if not engine["active_market"](refreshed):

        return skip(
            asset,
            "Market no longer active"
        )

    if number(
        refreshed.get("floor_strike")
    ) != number(
        market.get("floor_strike")
    ):

        return skip(
            asset,
            "Contract strike changed"
        )

    if refreshed.get("cap_strike") is not None:

        return skip(
            asset,
            "Unsupported contract structure"
        )

    close = engine["epoch"](
        refreshed.get("close_time")
    )

    if (
        close is None
        or not MIN_SECONDS
        <= close - time.time()
        <= MAX_SECONDS
    ):

        return skip(
            asset,
            "Insufficient time remaining"
        )

    rows = engine["analyze_market"](
        refreshed
    )

    if not rows:

        return skip(
            asset,
            "Independent price unavailable"
        )

    valid = []

    for item in rows:

        stamp = number(
            item.get("source_time")
        )

        if stamp is None:
            continue

        if not 0 <= time.time() - stamp <= MAX_PRICE_AGE:
            continue

        m1 = number(
            item.get("momentum_1m")
        )

        m3 = number(
            item.get("momentum_3m")
        )

        distance = number(
            item.get("distance_pct")
        )

        if (
            m1 is None
            or m3 is None
            or distance is None
        ):

            continue

        side = item.get("side")

        if side not in ("yes", "no"):
            continue

        sign = 1 if side == "yes" else -1

        if (
            distance > 0
            and sign * m1 > 0
            and sign * m3 > 0
            and item.get("reversal")
            == "ALIGNED MOMENTUM"
        ):

            valid.append(item)

    if len(valid) != 1:

        return skip(
            asset,
            "Trend mixed or insufficient fresh history"
        )

    best = valid[0]

    book = inspect_book(
        engine,
        ticker,
        best["side"]
    )

    if not book:

        return skip(
            asset,
            "Executable liquidity unavailable"
        )

    if (
        time.time() - best["source_time"]
        > MAX_PRICE_AGE
    ):

        return skip(
            asset,
            "Underlying price became stale"
        )

    if close - time.time() < MIN_SECONDS:

        return skip(
            asset,
            "Too close to expiration"
        )

    direction = (
        "UP"
        if best["side"] == "yes"
        else "DOWN"
    )

    price = number(best.get("price"))
    strike = number(best.get("strike"))

    if price is None or strike is None:

        return skip(
            asset,
            "Price or strike unavailable"
        )

    probability = number(
        best.get("probability")
    )

    edge = number(
        best.get("edge_after_fees")
    )

    # The current engine has no validated
    # probability or fee-adjusted edge model.
    # Do not manufacture a TAKE signal.

    lines = [
        f"🟡 {asset} | SKIP",
        f"Trend: {direction}",
        f"Target: ${strike:g}",
        f"Independent price: ${price:g}",
        f"Distance: ${price - strike:+g}",
        f"Entry ask: {book['ask']:.0%}",
        f"Spread: {book['spread']:.1%}",
        f"Available size: {book['size']:g}",
        f"Expiry: {expiry_label(close)}",
        f"Feed: {best.get('source', 'Unknown')}"
    ]

    if probability is None or edge is None:

        lines.append(
            "Reason: After-fee edge unverified."
        )

    else:

        lines.append(
            "Reason: Probability model not validated."
        )

    return "\n".join(lines)


def analyze_screenshot(engine, result):

    if not result:

        return (
            "🟡 SKIP\n"
            "Screenshot unreadable."
        )

    legs = result.get("legs", {})

    if not legs:

        return (
            "🟡 SKIP\n"
            "No identifiable contracts."
        )

    if len(legs) > 1:

        return (
            "🟡 SKIP COMBO\n"
            "Joint probability and combo "
            "entry quote not verified."
        )

    row = next(iter(legs.values()))

    try:

        return analyze_contract(
            engine,
            row
        )

    except Exception as exc:

        log(
            "MARKET ANALYSIS ERROR",
            type(exc).__name__
        )

        return skip(
            row["asset"],
            "Live data verification failed"
        )


def install_reader(engine):

    original = engine["handle"]

    def handle(message):

        chat = str(
            message.get("chat", {}).get("id", "")
        )

        if chat != str(engine["OWNER"]):
            return

        photos = message.get("photo", [])
        document = message.get("document") or {}

        file_id = None

        if photos:

            file_id = photos[-1].get("file_id")

        elif document.get(
            "mime_type", ""
        ).startswith("image/"):

            file_id = document.get("file_id")

        if not file_id:

            return original(message)

        stamp = message.get("date")

        if (
            not isinstance(stamp, (int, float))
            or not -5 <= time.time() - stamp <= 120
        ):

            send(
                engine,
                chat,
                "🟡 SKIP\nScreenshot message expired."
            )

            return

        started = time.monotonic()

        log("SCREENSHOT RECEIVED")

        try:

            with tempfile.TemporaryDirectory() as folder:

                path = Path(folder) / "screen.jpg"

                if not download(
                    engine,
                    file_id,
                    path
                ):

                    send(
                        engine,
                        chat,
                        "🟡 SKIP\nImage download failed."
                    )

                    return

                result = read_review(path)

            reply = analyze_screenshot(
                engine,
                result
            )

            send(
                engine,
                chat,
                reply
            )

            log(
                "DECISION COMPLETE",
                round(
                    time.monotonic() - started,
                    2
                ),
                "SECONDS"
            )

        except Exception as exc:

            log(
                "PIPELINE ERROR",
                type(exc).__name__
            )

            send(
                engine,
                chat,
                "🟡 SKIP\nAnalysis unavailable."
            )

    engine["handle"] = handle

    return engine


def self_test():

    assert number("0.7783") == 0.7783
    assert number("invalid") is None
    assert number("nan") is None

    assert normalize_expiry(
        "01:30 PM ET"
    ) == "1:30 PM ET"

    assert "SKIP" in analyze_screenshot(
        {},
        None
    )

    assert "SKIP COMBO" in analyze_screenshot(
        {},
        {
            "legs": {
                "BTC": {},
                "XRP": {}
            }
        }
    )

    log("DECISION SELF TEST PASSED")


def main():

    self_test()

    guardian = load_module(
        GUARDIAN,
        "doom_guardian"
    )

    base = load_module(
        UNIFIED,
        "doom_unified"
    )

    original_loader = base["load_guardian"]

    def upgraded_loader():

        engine = original_loader()

        engine = guardian["install_guardian"](
            engine,
            base
        )

        engine = install_reader(engine)

        log(
            "CORE READY",
            "LIVE", LIVE,
            "DECISION_ENGINE", True,
            "TRADING", False
        )

        return engine

    base["load_guardian"] = upgraded_loader

    base["__name__"] = "__main__"

    base["boot_unified"]()


if __name__ == "__main__":
    main()
