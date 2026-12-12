
import os
import re
import time
import math
import tempfile
import urllib.request

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from PIL import Image, ImageOps

import doom_review_ocr as vision

VERSION = "DOOM MULTI MARKET V2"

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
MAX_ANALYSIS_SECONDS = 75

GRID_TARGET = re.compile(
    r"\bTarget(?:[ \t]+Price)?"
    r"[ \t]*:?[ \t]*\$[ \t]*"
    r"(\d[\d,]*(?:\.\d+)?)",
    re.I
)

ORIGINAL_EXTRACT = vision.extract_prices


def log(*args):

    print(VERSION, *args, flush=True)


def number(value):

    try:

        value = float(value)

        if math.isfinite(value):

            return value

    except (ValueError, TypeError):

        pass

    return None


def extract_grid_prices(block):

    strike, current, expiry, pending = (
        ORIGINAL_EXTRACT(block)
    )

    if pending:

        return None, current, expiry, pending

    if strike is None:

        targets = {
            vision.clean_price(value)
            for value in GRID_TARGET.findall(block)
        }

        targets.discard(None)

        if len(targets) == 1:

            strike = next(iter(targets))

    return strike, current, expiry, pending


vision.extract_prices = extract_grid_prices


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


def read_markets(path):

    with Image.open(path) as original:

        image = ImageOps.exif_transpose(
            original
        ).convert("RGB")

    image.thumbnail((1600, 3200))

    width, height = image.size

    candidates = []

    def collect(picture):

        try:

            result = vision.parse(
                vision.neural_text(picture)
            )

            if result:

                candidates.append(result)

        except Exception as exc:

            log(
                "OCR ERROR",
                type(exc).__name__
            )

    collect(image)

    full = (
        candidates[0]
        if candidates else None
    )

    grid = (
        not full
        or len(full["legs"]) > 1
        or any(
            not row["strike"]
            for row in full["legs"].values()
        )
    )

    if grid:

        collect(
            image.crop(
                (0, 0, width // 2, height)
            )
        )

        collect(
            image.crop(
                (width // 2, 0, width, height)
            )
        )

    if not candidates:

        fallback = vision.parse(
            vision.backup_text(image)
        )

        if fallback:

            candidates.append(fallback)

    if not candidates:

        return None

    legs = {}
    conflicts = set()

    for candidate in candidates:

        for asset, row in candidate["legs"].items():

            if asset not in legs:

                legs[asset] = dict(row)
                continue

            old = legs[asset]

            if (
                old.get("strike")
                and row.get("strike")
                and old["strike"] != row["strike"]
            ):

                conflicts.add(asset)

            if (
                old.get("expiry")
                and row.get("expiry")
                and old["expiry"] != row["expiry"]
            ):

                conflicts.add(asset)

            for field in (
                "strike",
                "current",
                "expiry"
            ):

                if not old.get(field):

                    old[field] = row.get(field)

            old["pending"] = (
                old.get("pending", False)
                or row.get("pending", False)
            )

    for asset in conflicts:

        legs[asset]["strike"] = None

    for asset, row in legs.items():

        log(
            "GRID MARKET",
            asset,
            "TARGET",
            row.get("strike"),
            "EXPIRY",
            row.get("expiry")
        )

    return {
        "legs": legs,
        "total": max(
            (
                candidate.get("total") or 0
                for candidate in candidates
            ),
            default=0
        )
    }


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


def same_strike(displayed, exchange):

    try:

        first = Decimal(str(displayed))
        second = Decimal(str(exchange))

        return (
            first.is_finite()
            and second.is_finite()
            and first > 0
            and first == second
        )

    except (
        InvalidOperation,
        ValueError,
        TypeError
    ):

        return False


def find_contract(engine, row):

    asset = row["asset"]

    if row.get("pending"):

        return None, "Target pending"

    if not row.get("strike"):

        return None, "Target unreadable"

    displayed_expiry = normalize_expiry(
        row.get("expiry")
    )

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

        if market.get("cap_strike") is not None:

            continue

        if not same_strike(
            row["strike"],
            market.get("floor_strike")
        ):

            continue

        close = engine["epoch"](
            market.get("close_time")
        )

        if close is None:

            continue

        remaining = close - time.time()

        if not MIN_SECONDS <= remaining <= MAX_SECONDS:

            continue

        if displayed_expiry:

            if normalize_expiry(
                expiry_label(close)
            ) != displayed_expiry:

                continue

        matches.append(market)

    if len(matches) != 1:

        return None, "Exact active contract not found"

    return matches[0], None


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

    if size < 1:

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
            "Live quote unavailable"
        )

    if not engine["active_market"](refreshed):

        return skip(
            asset,
            "Contract closed"
        )

    if not same_strike(
        row["strike"],
        refreshed.get("floor_strike")
    ):

        return skip(
            asset,
            "Target changed"
        )

    if refreshed.get("cap_strike") is not None:

        return skip(
            asset,
            "Unsupported contract"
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

    aligned = []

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

            aligned.append(item)

    if len(aligned) != 1:

        return skip(
            asset,
            "Mixed trend or insufficient history"
        )

    best = aligned[0]

    direction = (
        "UP"
        if best["side"] == "yes"
        else "DOWN"
    )

    book = inspect_book(
        engine,
        ticker,
        best["side"]
    )

    if not book:

        return skip(
            asset,
            "No executable liquidity"
        )

    if (
        time.time() - best["source_time"]
        > MAX_PRICE_AGE
    ):

        return skip(
            asset,
            "Price became stale"
        )

    if close - time.time() < MIN_SECONDS:

        return skip(
            asset,
            "Expiration too close"
        )

    price = number(best.get("price"))
    strike = number(best.get("strike"))

    if price is None or strike is None:

        return skip(
            asset,
            "Price unavailable"
        )

    arrow = (
        "⬆️" if direction == "UP" else "⬇️"
    )

    return "\n".join([
        f"{arrow} {asset} | {direction} LEAN",
        f"Target: ${strike}",
        f"Live price: ${price}",
        f"Distance: ${price - strike:+.8g}",
        "Trend: 1m + 3m aligned",
        f"Entry: {book['ask']:.1%}",
        f"Spread: {book['spread']:.1%}",
        f"Liquidity: {book['size']:g}",
        f"Expiry: {expiry_label(close)}",
        "Entry decision: SKIP — edge unverified"
    ])


def analyze_screenshot(engine, result):

    if not result:

        return "🟡 SKIP\nScreenshot unreadable."

    legs = result.get("legs", {})

    if not legs:

        return "🟡 SKIP\nNo markets recognized."

    started = time.monotonic()

    reports = [
        "DOOM | LIVE MARKET SCAN",
        f"Markets recognized: {len(legs)}"
    ]

    for asset, row in legs.items():

        if (
            time.monotonic() - started
            > MAX_ANALYSIS_SECONDS
        ):

            reports.append(
                skip(asset, "Analysis time limit")
            )

            continue

        try:

            reports.append(
                analyze_contract(engine, row)
            )

        except Exception as exc:

            log(
                "ANALYSIS ERROR",
                asset,
                type(exc).__name__
            )

            reports.append(
                skip(asset, "Live data unavailable")
            )

    if len(legs) > 1:

        reports.append(
            "COMBO: SKIP\n"
            "Individual trends assessed. "
            "Joint probability, selected sides "
            "and executable combo price "
            "not verified."
        )

    return "\n\n".join(reports)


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

                result = read_markets(path)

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

    sample = """
XRP 15 min
Target $0.7795
54% 46%
SOL 15 min
Target $57.8082
65% 35%
HYPE 15 min
Target $59.3674
"""

    result = vision.parse(sample)

    assert len(result["legs"]) == 3

    assert (
        result["legs"]["XRP"]["strike"]
        == "0.7795"
    )

    assert (
        result["legs"]["SOL"]["strike"]
        == "57.8082"
    )

    assert (
        result["legs"]["HYPE"]["strike"]
        == "59.3674"
    )

    detail = vision.parse("""
BTC 15 min
11:30 PM ET target Now -$35.99
$47,477.42 $47,441.43
TARGET
$47,448
""")

    assert (
        detail["legs"]["BTC"]["strike"]
        == "47477.42"
    )

    assert same_strike(
        "0.7795",
        0.7795
    )

    assert not same_strike(
        "0.7795",
        0.7796
    )

    log("GRID REGRESSION TEST PASSED")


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
            "GRID_READER", True,
            "MULTI_MARKET", True,
            "TRADING", False
        )

        return engine

    base["load_guardian"] = upgraded_loader

    base["__name__"] = "__main__"

    base["boot_unified"]()


if __name__ == "__main__":

    main()
