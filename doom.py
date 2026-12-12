
# ==========================================================
# DOOM V12.3 - AUTOMATIC SCREENSHOT INTELLIGENCE
# Unified scanner + sequential screenshot analysis + Guardian
# Shadow first. No automated trading.
# ==========================================================

import os
import re
import time
import json
import hashlib
import tempfile
import subprocess
import urllib.request

from pathlib import Path
from decimal import Decimal, InvalidOperation
from collections import defaultdict
from datetime import datetime, timezone

VERSION = "DOOM V12.3"

BASE_URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    "doom-v12.2-unified/doom.py"
)

# Force shadow mode for this release.
os.environ["DOOM_SHADOW_MODE"] = "1"
os.environ["DOOM_UNIFIED_LIVE"] = "0"

AUTO_SIZE = 2
MIN_SECONDS = 60
SESSION_TTL = 180
MAX_IMAGES = 12
MAX_IMAGE_BYTES = 10000000

HISTORY = defaultdict(dict)
SEEN_IMAGES = defaultdict(dict)

ALIASES = {
    "BTC": "BTC",
    "BITCOIN": "BTC",
    "ETH": "ETH",
    "ETHEREUM": "ETH",
    "SOL": "SOL",
    "SOLANA": "SOL",
    "XRP": "XRP",
    "DOGE": "DOGE",
    "DOGECOIN": "DOGE",
    "BNB": "BNB",
    "NEAR": "NEAR",
    "ZEC": "ZEC",
    "ZCASH": "ZEC",
    "HYPE": "HYPE",
    "HYPERLIQUID": "HYPE",
    "ADA": "ADA",
    "AVAX": "AVAX",
    "LTC": "LTC",
    "TON": "TON",
    "WTI OIL": "WTI",
    "WTI CRUDE OIL": "WTI",
    "WTI": "WTI",
    "BRENT CRUDE OIL": "BRENT",
    "BRENT OIL": "BRENT",
    "BRENT": "BRENT",
    "NATURAL GAS": "NATGAS",
    "NAT GAS": "NATGAS",
    "NATGAS": "NATGAS",
    "GOLD": "GOLD",
    "SILVER": "SILVER",
    "COPPER": "COPPER",
    "PLATINUM": "PLATINUM",
    "PALLADIUM": "PALLADIUM",
    "COFFEE": "COFFEE"
}

for pair in (
    "AUDUSD", "EURUSD", "GBPUSD",
    "USDCAD", "USDJPY", "USDMXN",
    "USDCHF", "NZDUSD", "USDCNY",
    "USDCNH", "USDHKD", "USDSGD",
    "USDZAR", "USDTRY", "USDINR",
    "USDKRW", "USDPLN", "USDTHB"
):

    ALIASES[pair] = pair
    ALIASES[pair[:3] + "/" + pair[3:]] = pair

NAME_PATTERN = re.compile(
    r"\b(" +
    "|".join(
        re.escape(name)
        for name in sorted(
            ALIASES,
            key=len,
            reverse=True
        )
    )
    + r")\s*15\s*(?:min|m)\b",
    re.I
)

NUMBER = r"\d[\d,]*(?:\.\d+)?"

TARGET_PATTERN = re.compile(
    r"(?:price\s+to\s+beat|target)"
    r"\s*[:$ ]*\s*(" + NUMBER + ")",
    re.I
)

DOLLAR_PATTERN = re.compile(
    r"\$\s*(" + NUMBER + ")"
)

PERCENT_PATTERN = re.compile(
    r"(?<!\d)(100|[0-9]{1,2})\s*%"
)

COUNTDOWN_PATTERN = re.compile(
    r"(?<!\d)(1[0-5]|[0-9]):([0-5]\d)(?!\d)"
)


def log(event, **data):

    print(
        VERSION,
        event,
        json.dumps(data, default=str),
        flush=True
    )


def decimal_value(value):

    try:

        result = Decimal(
            str(value).replace(",", "")
        )

        if not result.is_finite():
            return None

        return result

    except (
        InvalidOperation,
        ValueError,
        TypeError
    ):

        return None


def utc():

    return datetime.now(
        timezone.utc
    ).isoformat()


# ==========================================================
# OCR
# ==========================================================

def ocr_text(path, mode):

    result = subprocess.run(
        [
            "tesseract",
            str(path),
            "stdout",
            "--psm",
            str(mode)
        ],
        capture_output=True,
        text=True,
        timeout=12,
        check=True
    )

    return result.stdout


def normalize(text):

    return (
        text.replace("\u00a0", " ")
        .replace("％", "%")
        .replace("−", "-")
    )


# ==========================================================
# COUNTDOWN DETECTION
# ==========================================================

def countdown_from_text(text):

    # The status-bar clock may also look like a timer.
    # Restrict detection to the 15-minute header.

    first_market = NAME_PATTERN.search(text)

    header = (
        text[:first_market.start()]
        if first_market
        else text[:400]
    )

    header_match = re.search(
        r"\b15\s*min\b",
        header,
        re.I
    )

    if not header_match:
        return None

    region = header[
        header_match.end():
    ]

    candidates = []

    for match in COUNTDOWN_PATTERN.finditer(
        region
    ):

        seconds = (
            int(match.group(1)) * 60
            + int(match.group(2))
        )

        if 0 <= seconds <= 900:
            candidates.append(seconds)

    unique = set(candidates)

    if len(unique) != 1:
        return None

    return unique.pop()


# ==========================================================
# MARKET CARD PARSING
# ==========================================================

def parse_card(asset, block):

    target = None
    current = None

    target_match = TARGET_PATTERN.search(
        block
    )

    if target_match:

        target = decimal_value(
            target_match.group(1)
        )

    # Kalshi sometimes places both column labels
    # above their numeric values.

    dollars = [
        decimal_value(value)
        for value in DOLLAR_PATTERN.findall(block)
    ]

    dollars = [
        value for value in dollars
        if value is not None and value > 0
    ]

    if target is None and dollars:

        # Only use this fallback when the target
        # label exists and the numeric row is clear.

        lines = block.splitlines()

        for index, line in enumerate(lines):

            if not re.search(
                r"price\s+to\s+beat|target",
                line,
                re.I
            ):
                continue

            for candidate in lines[
                index + 1:index + 4
            ]:

                values = DOLLAR_PATTERN.findall(
                    candidate
                )

                if len(values) >= 2:

                    target = decimal_value(
                        values[0]
                    )

                    current = decimal_value(
                        values[1]
                    )

                    break

            if target is not None:
                break

    if target is None or target <= 0:
        return None

    # Prefer an explicit Now value when available.

    if current is None:

        now_match = re.search(
            r"\bnow\b[^\n]*\n"
            r"\s*\$\s*(" + NUMBER + ")",
            block,
            re.I
        )

        if now_match:

            current = decimal_value(
                now_match.group(1)
            )

    # Handle the two-column numeric row.

    if current is None:

        for line in block.splitlines():

            values = [
                decimal_value(value)
                for value in
                DOLLAR_PATTERN.findall(line)
            ]

            if len(values) >= 2:

                if values[0] == target:

                    current = values[1]
                    break

    if current is not None:

        if (
            current <= 0
            or abs(current - target) / target
            > Decimal("0.10")
        ):

            current = None

    percentages = [
        int(value)
        for value in
        PERCENT_PATTERN.findall(block)
    ]

    pairs = []

    for index in range(
        len(percentages) - 1
    ):

        first = percentages[index]
        second = percentages[index + 1]

        if first + second == 100:

            pairs.append(
                (first, second)
            )

    up = None
    down = None

    if len(set(pairs)) == 1:

        up, down = pairs[0]

    return {
        "asset": asset,
        "strike": str(target),
        "price": (
            str(current)
            if current is not None
            else None
        ),
        "up": up,
        "down": down,
        "percentages_verified": False
    }


def parse_text(text):

    text = normalize(text)

    matches = list(
        NAME_PATTERN.finditer(text)
    )

    rows = []

    for index, match in enumerate(matches):

        name = match.group(1).upper()

        asset = ALIASES[name]

        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )

        block = text[
            match.end():end
        ]

        row = parse_card(
            asset,
            block
        )

        if row:
            rows.append(row)

    return {
        "countdown": countdown_from_text(text),
        "rows": rows
    }


# ==========================================================
# MULTIPLE OCR PASSES
# ==========================================================

def read_screenshot_v123(path):

    if Path(path).stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError("Image too large")

    observations = defaultdict(list)
    timers = []

    for mode in (6, 11, 3):

        try:

            parsed = parse_text(
                ocr_text(path, mode)
            )

            timer = parsed["countdown"]

            if timer is not None:
                timers.append(timer)

            for row in parsed["rows"]:

                observations[
                    row["asset"]
                ].append(row)

        except Exception as exc:

            log(
                "OCR PASS ERROR",
                mode=mode,
                error_type=type(exc).__name__
            )

    countdown = None

    if timers and len(set(timers)) == 1:
        countdown = timers[0]

    rows = []

    for asset, candidates in observations.items():

        strikes = {
            row["strike"]
            for row in candidates
        }

        if len(strikes) != 1:

            log(
                "OCR STRIKE CONFLICT",
                asset=asset
            )

            continue

        prices = {
            row["price"]
            for row in candidates
            if row["price"] is not None
        }

        percentages = {
            (row["up"], row["down"])
            for row in candidates
            if row["up"] is not None
        }

        row = dict(candidates[0])

        row["price"] = (
            next(iter(prices))
            if len(prices) == 1
            else None
        )

        if len(percentages) == 1:

            row["up"], row["down"] = (
                next(iter(percentages))
            )

        else:

            row["up"] = None
            row["down"] = None

        row["ocr_passes"] = len(candidates)

        rows.append(row)

    return {
        "countdown": countdown,
        "rows": rows,
        "targets": [
            float(row["strike"])
            for row in rows
        ],
        "assets": sorted({
            row["asset"]
            for row in rows
        })
    }


# ==========================================================
# SEQUENTIAL SCREENSHOT COMPARISON
# ==========================================================

def compare_readings(previous, current):

    old_timer = previous.get("countdown")
    new_timer = current.get("countdown")

    if old_timer is None or new_timer is None:
        return []

    elapsed = old_timer - new_timer

    if not 0 < elapsed <= 180:
        return []

    if previous["strike"] != current["strike"]:
        return []

    events = []

    old_price = decimal_value(
        previous.get("price")
    )

    new_price = decimal_value(
        current.get("price")
    )

    strike = decimal_value(
        current["strike"]
    )

    if (
        old_price is not None
        and new_price is not None
        and strike is not None
    ):

        if old_price < strike < new_price:

            events.append(
                "REFERENCE DOWN TO UP CROSS"
            )

        elif new_price < strike < old_price:

            events.append(
                "REFERENCE UP TO DOWN CROSS"
            )

        if (
            old_price > strike
            and new_price > strike
            and new_price < old_price
        ):

            events.append(
                "UP DISTANCE WEAKENING"
            )

        if (
            old_price < strike
            and new_price < strike
            and new_price > old_price
        ):

            events.append(
                "DOWN DISTANCE WEAKENING"
            )

    old_up = previous.get("up")
    new_up = current.get("up")

    if old_up is not None and new_up is not None:

        change = new_up - old_up

        if abs(change) >= 5:

            events.append(
                f"Displayed UP change {change:+d}pp"
            )

        if old_up < 50 < new_up:

            events.append(
                "DISPLAYED DOWN TO UP FLIP"
            )

        elif new_up < 50 < old_up:

            events.append(
                "DISPLAYED UP TO DOWN FLIP"
            )

    return events


# ==========================================================
# SESSION MANAGEMENT
# ==========================================================

def ingest_result(engine, chat, result):

    now = time.time()

    session = engine["SESSIONS"].get(chat)

    if (
        not session
        or now - session["time"] > SESSION_TTL
    ):

        session = {
            "time": now,
            "targets": set(),
            "assets": set(),
            "images": 0,
            "cards": {},
            "events": []
        }

        HISTORY.pop(chat, None)

    if session["images"] >= MAX_IMAGES:

        return session

    session.setdefault("cards", {})
    session.setdefault("events", [])

    timer = result["countdown"]

    for row in result["rows"]:

        row = dict(row)

        row["countdown"] = timer
        row["received"] = now

        asset = row["asset"]

        old = HISTORY[chat].get(asset)

        if old:

            old_timer = old.get("countdown")

            # Ignore older readings for the same
            # strike and countdown sequence.

            if (
                old["strike"] == row["strike"]
                and old_timer is not None
                and timer is not None
                and timer >= old_timer
            ):

                continue

            for event in compare_readings(
                old,
                row
            ):

                session["events"].append(
                    asset + " | " + event
                )

        HISTORY[chat][asset] = row

        session["cards"][asset] = row

    session["images"] += 1
    session["time"] = now

    session["targets"] = {
        float(row["strike"])
        for row in session["cards"].values()
    }

    session["assets"] = set(
        session["cards"]
    )

    session["events"] = session["events"][-30:]

    engine["SESSIONS"][chat] = session

    return session


# ==========================================================
# ASSET + STRIKE + EXPIRY MATCHING
# ==========================================================

def match_targets_v123(engine, session, markets):

    matched = {}

    for asset, card in session.get(
        "cards", {}
    ).items():

        strike = decimal_value(
            card["strike"]
        )

        timer = card.get("countdown")

        if strike is None or timer is None:
            continue

        candidates = []

        for ticker, market in markets.items():

            if engine["asset_of"](ticker) != asset:
                continue

            if not engine["active_market"](market):
                continue

            if market.get("cap_strike") is not None:
                continue

            actual = decimal_value(
                market.get("floor_strike")
            )

            if actual is None:
                continue

            # Allow only rounding consistent with
            # the screenshot's displayed precision.

            precision = max(
                0,
                -strike.as_tuple().exponent
            )

            tolerance = (
                Decimal("0.5")
                * Decimal(10) ** -precision
            )

            if abs(actual - strike) > tolerance:
                continue

            expiry = engine["epoch"](
                market.get("close_time")
            )

            if expiry is None:
                continue

            remaining = expiry - time.time()

            if not 0 < remaining <= 900:
                continue

            expected = timer - (
                time.time() - card["received"]
            )

            if expected <= 0:
                continue

            if abs(remaining - expected) > 25:
                continue

            candidates.append(market)

        if len(candidates) == 1:

            market = candidates[0]

            matched[
                market["ticker"]
            ] = market

        else:

            log(
                "CONTRACT MATCH GAP",
                asset=asset,
                candidates=len(candidates)
            )

    return matched


# ==========================================================
# AUTOMATIC SCREENSHOT REPORT
# ==========================================================

def screenshot_report(engine, chat, session):

    lines = [
        "DOOM V12.3 | SCREENSHOT INTELLIGENCE",
        "",
        f"Images: {session['images']}",
        f"Unique markets: {len(session['cards'])}",
        ""
    ]

    for asset, row in sorted(
        session["cards"].items()
    ):

        timer = row.get("countdown")

        timer_text = (
            f"{timer}s"
            if timer is not None
            else "Unverified"
        )

        lines.append(
            f"{asset} | Strike {row['strike']}"
        )

        lines.append(
            f"Screenshot price: {row['price']}"
        )

        if row["up"] is not None:

            lines.append(
                f"Displayed UP {row['up']}% | "
                f"DOWN {row['down']}%"
            )

        lines.append(
            f"Captured countdown: {timer_text}"
        )

        lines.append("")

    if session["events"]:

        lines.append(
            "SEQUENTIAL OBSERVATIONS"
        )

        lines.extend(
            session["events"][-8:]
        )

    lines.extend([
        "",
        "Screenshot freshness not authenticated.",
        "Displayed percentages are not forecasts.",
        "No automated trades."
    ])

    engine["send"](
        chat,
        "\n".join(lines)
    )


# ==========================================================
# AUTOMATIC LIVE VERIFICATION
# ==========================================================

def analyze_v123(engine, original, chat, size):

    session = engine["SESSIONS"].get(chat)

    if not session:

        engine["send"](
            chat,
            "Send screenshots first."
        )

        return

    cards = session.get("cards", {})

    eligible = []

    for row in cards.values():

        timer = row.get("countdown")

        if timer is None:
            continue

        remaining = timer - (
            time.time() - row["received"]
        )

        if remaining >= MIN_SECONDS:
            eligible.append(row)

    if len(eligible) < size:

        engine["send"](
            chat,
            "DOOM V12.3 | NO VERIFIED COMBO\n"
            f"Requested legs: {size}\n"
            f"Eligible screenshot cards: "
            f"{len(eligible)}\n"
            "Countdown, coverage or freshness "
            "requirements not met."
        )

        return

    # Original V12 analysis calls our stricter
    # asset/strike/expiry matching function.

    original(chat, size)


# ==========================================================
# AUTOMATIC IMAGE HANDLING
# ==========================================================

def add_image_v123(engine, chat, file_id):

    with tempfile.TemporaryDirectory() as folder:

        path = Path(folder) / "market.jpg"

        engine["download_image"](
            file_id,
            path
        )

        digest = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()

        now = time.time()

        for key, stamp in list(
            SEEN_IMAGES[chat].items()
        ):

            if now - stamp > SESSION_TTL:

                SEEN_IMAGES[chat].pop(
                    key, None
                )

        if digest in SEEN_IMAGES[chat]:
            return

        result = read_screenshot_v123(path)

        SEEN_IMAGES[chat][digest] = now

    if not result["rows"]:

        engine["send"](
            chat,
            "No complete market cards recognized. "
            "Send an original screenshot."
        )

        return

    session = ingest_result(
        engine,
        chat,
        result
    )

    screenshot_report(
        engine,
        chat,
        session
    )

    # Automatic analysis, no /analyze required.

    engine["analyze_session"](
        chat,
        AUTO_SIZE
    )


# ==========================================================
# SHADOW SCREENSHOT FIXTURE TEST
# ==========================================================

def shadow_fixture_test(engine):

    folder = Path(
        os.getenv(
            "DOOM_SHADOW_SCREENSHOT_DIR",
            "/app/test-screenshots"
        )
    )

    if not folder.is_dir():

        log(
            "SHADOW FIXTURES MISSING",
            directory=str(folder)
        )

        return

    paths = sorted(
        path for path in folder.iterdir()
        if path.is_file()
        and path.suffix.lower() in {
            ".png", ".jpg", ".jpeg", ".webp"
        }
    )[:MAX_IMAGES]

    results = []

    for path in paths:

        try:

            result = read_screenshot_v123(path)

            results.append(result)

            log(
                "SHADOW OCR RESULT",
                image=path.name,
                countdown=result["countdown"],
                rows=result["rows"]
            )

        except Exception as exc:

            log(
                "SHADOW OCR ERROR",
                image=path.name,
                error_type=type(exc).__name__
            )

    # Replay in descending countdown order.
    # Historical images must never be treated
    # as current trading opportunities.

    results.sort(
        key=lambda result: (
            result["countdown"]
            if result["countdown"] is not None
            else -1
        ),
        reverse=True
    )

    chat = "shadow-local"

    engine["SESSIONS"].pop(chat, None)
    HISTORY.pop(chat, None)

    for result in results:

        ingest_result(
            engine,
            chat,
            result
        )

    session = engine["SESSIONS"].get(chat)

    if session:

        screenshot_report(
            engine,
            chat,
            session
        )

        log(
            "SHADOW FIXTURE SUMMARY",
            images=session["images"],
            markets=len(session["cards"]),
            events=session["events"],
            live_entry=False,
            trading=False
        )


# ==========================================================
# GUARDIAN INTEGRATION
# ==========================================================

def install_v123(engine):

    original_analyze = engine[
        "analyze_session"
    ]

    original_handle = engine["handle"]

    engine["VERSION"] = VERSION

    engine["read_screenshot"] = (
        read_screenshot_v123
    )

    engine["match_targets"] = (
        lambda session, markets:
        match_targets_v123(
            engine,
            session,
            markets
        )
    )

    engine["add_image"] = (
        lambda chat, file_id:
        add_image_v123(
            engine,
            chat,
            file_id
        )
    )

    engine["analyze_session"] = (
        lambda chat, size:
        analyze_v123(
            engine,
            original_analyze,
            chat,
            size
        )
    )

    def handle_v123(message):

        chat = str(
            message.get(
                "chat", {}
            ).get("id", "")
        )

        if chat != engine["OWNER"]:
            return

        text = message.get(
            "text", ""
        ).strip()

        if text.lower() == "/clear":

            HISTORY.pop(chat, None)
            SEEN_IMAGES.pop(chat, None)

        original_handle(message)

    engine["handle"] = handle_v123

    log(
        "V123 ENGINE INSTALLED",
        automatic_analysis=True,
        commodity_aliases=True,
        countdown_detection=True,
        sequential_comparison=True,
        guardian=True,
        trading=False
    )

    return engine


# ==========================================================
# BUILT-IN PARSER SELF TEST
# ==========================================================

def self_test():

    sample = """
    7:58
    15 min
    1:51

    WTI Oil 15 min
    Price to beat Now
    $76.48 $76.49
    66%
    34%

    Brent Crude Oil 15 min
    Price to beat Now
    $82.96 $82.93
    10%
    90%

    Natural Gas 15 min
    Price to beat Now
    $3.42863 $3.42276
    8%
    92%
    """

    result = parse_text(sample)

    assert result["countdown"] == 111

    rows = {
        row["asset"]: row
        for row in result["rows"]
    }

    assert set(rows) == {
        "WTI", "BRENT", "NATGAS"
    }

    assert rows["WTI"]["strike"] == "76.48"
    assert rows["BRENT"]["strike"] == "82.96"
    assert rows["NATGAS"]["strike"] == "3.42863"

    assert rows["WTI"]["up"] == 66

    old = {
        "strike": "0.0473803",
        "price": "0.0473946",
        "up": 69,
        "countdown": 123
    }

    new = {
        "strike": "0.0473803",
        "price": "0.0473938",
        "up": 62,
        "countdown": 102
    }

    events = compare_readings(old, new)

    assert "UP DISTANCE WEAKENING" in events

    assert (
        "Displayed UP change -7pp"
        in events
    )

    log(
        "PARSER SELF TEST PASSED",
        aliases=True,
        countdown=True,
        sequential_comparison=True
    )


# ==========================================================
# LOAD EXISTING UNIFIED SCANNER
# ==========================================================

def fetch_base():

    delay = 5

    while True:

        try:

            with urllib.request.urlopen(
                BASE_URL,
                timeout=40
            ) as response:

                return response.read().decode(
                    "utf-8"
                )

        except Exception as exc:

            log(
                "BASE SOURCE RETRY",
                error_type=type(exc).__name__
            )

            time.sleep(delay)

            delay = min(
                120,
                delay * 2
            )


def main():

    self_test()

    source = fetch_base()

    required = [
        "def load_guardian(",
        "def shadow_test(",
        "def boot_unified("
    ]

    if not all(
        marker in source
        for marker in required
    ):

        raise RuntimeError(
            "V12.2 compatibility failure"
        )

    base = {
        "__name__": "doom_v122_base",
        "__file__": "/app/doom.py"
    }

    exec(
        compile(
            source,
            "doom_v122_base.py",
            "exec"
        ),
        base
    )

    original_loader = base["load_guardian"]

    def load_guardian_upgrade():

        engine = original_loader()

        return install_v123(engine)

    def fixture_runner():

        engine = base.get("ENGINE")

        if engine:

            shadow_fixture_test(engine)

    base["VERSION_UNIFIED"] = VERSION

    base["load_guardian"] = (
        load_guardian_upgrade
    )

    base["shadow_test"] = fixture_runner

    # Keep scanner execution in its original
    # namespace and retain the existing hooks.

    base["__name__"] = "__main__"

    log(
        "STARTUP",
        shadow=True,
        telegram_pollers=0,
        trading=False
    )

    base["boot_unified"]()


if __name__ == "__main__":

    main()
