# ==========================================================
# DOOM V13.2 - SCREENSHOT RELIABILITY
# Automatic combo recognition
# Missing heading recovery
# Countdown detection
# Strict incomplete-position protection
# Shadow only - No automated trading
# ==========================================================

import os
import re
import time
import json
import tempfile
import subprocess
import urllib.request

from pathlib import Path
from decimal import Decimal

VERSION = "DOOM V13.2"

BASE_URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    "doom-v13.1-position-reader/doom.py"
)

os.environ["DOOM_SHADOW_MODE"] = "1"
os.environ["DOOM_V13_LIVE"] = "0"
os.environ["DOOM_UNIFIED_LIVE"] = "0"

MAX_LEGS = 21

ASSETS = {
    "BTC", "ETH", "SOL", "XRP", "DOGE",
    "BNB", "HYPE", "NEAR", "ZEC", "ADA",
    "AVAX", "LTC", "GOLD", "SILVER",
    "WTI", "BRENT", "NATGAS", "COPPER"
}

ALIASES = {
    "BITCOIN": "BTC",
    "ETHEREUM": "ETH",
    "SOLANA": "SOL",
    "DOGECOIN": "DOGE",
    "WTI OIL": "WTI",
    "BRENT CRUDE OIL": "BRENT",
    "NATURAL GAS": "NATGAS"
}


def log(event, **data):

    print(
        VERSION,
        event,
        json.dumps(data, default=str),
        flush=True
    )


# ==========================================================
# SCREENSHOT PATTERNS
# ==========================================================

COMBO_PATTERN = re.compile(
    r"(?i)\b(\d{1,2})\s*MARKET\s*COMBO\b"
)

HEADING_PATTERN = re.compile(
    r"(?i)Your\s+picks"
)

ASSET_PATTERN = re.compile(
    r"(?im)^\s*([A-Z][A-Z0-9 /]{1,30}?)"
    r"\s*15\s*min\b"
)

TARGET_PATTERN = re.compile(
    r"(?i)(?:(No|Yes)\s*[·•.:|-]?\s*)?"
    r"Target\s+Price\s*:\s*\$?\s*"
    r"(\d[\d,]*(?:\.\d+)?)"
)

PERCENT_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*%"
)

COUNTDOWN_PATTERN = re.compile(
    r"\b15\s*min\s+(\d{1,2}):([0-5]\d)\b",
    re.I
)

WINDOW_PATTERN = re.compile(
    r"(?i)\b(\d{1,2}):([0-5]\d)"
    r"\s*(AM|PM)\s*ET\s*target\b"
)


# ==========================================================
# NORMALIZATION
# ==========================================================

def normalize_asset(value):

    value = " ".join(
        value.upper().split()
    )

    return ALIASES.get(
        value,
        value.replace(" ", "").replace("/", "")
    )


def normalize_text(text):

    text = text.replace("−", "-")
    text = text.replace("’", "'")
    text = text.replace("PMET", "PM ET")
    text = text.replace("AMET", "AM ET")

    return text


def extract_countdown(text):

    values = set()

    for match in COUNTDOWN_PATTERN.finditer(text):

        seconds = (
            int(match.group(1)) * 60
            + int(match.group(2))
        )

        if 0 < seconds <= 900:
            values.add(seconds)

    if len(values) == 1:
        return next(iter(values))

    return None


def extract_window(text):

    matches = {
        (
            int(match.group(1)),
            int(match.group(2)),
            match.group(3).upper()
        )
        for match in WINDOW_PATTERN.finditer(text)
    }

    if len(matches) != 1:
        return None

    hour, minute, period = next(iter(matches))

    if not 1 <= hour <= 12:
        return None

    return f"{hour}:{minute:02d} {period} ET"


# ==========================================================
# IMPROVED COMBO PARSER
# ==========================================================

def parse_picks(text):

    text = normalize_text(text)

    heading = HEADING_PATTERN.search(text)

    totals = {
        int(match.group(1))
        for match in COMBO_PATTERN.finditer(text)
    }

    total = (
        next(iter(totals))
        if len(totals) == 1
        else None
    )

    if total is not None:
        if not 2 <= total <= MAX_LEGS:
            total = None

    countdown = extract_countdown(text)
    window = extract_window(text)

    # A combo count and multiple target-price
    # rows can establish the screenshot layout
    # even if OCR misses "Your picks".

    targets = list(
        TARGET_PATTERN.finditer(text)
    )

    recognized = bool(
        heading
        or (
            total is not None
            and len(targets) >= 2
        )
    )

    if not recognized:
        return None

    body = (
        text[heading.end():]
        if heading
        else text
    )

    combo = COMBO_PATTERN.search(body)

    if combo:
        body = body[:combo.start()]

    headers = list(
        ASSET_PATTERN.finditer(body)
    )

    legs = {}
    conflicts = set()

    for index, header in enumerate(headers):

        asset = normalize_asset(
            header.group(1)
        )

        if asset not in ASSETS:
            continue

        end = (
            headers[index + 1].start()
            if index + 1 < len(headers)
            else len(body)
        )

        block = body[header.end():end]

        target_matches = list(
            TARGET_PATTERN.finditer(block)
        )

        if len(target_matches) != 1:
            continue

        target = target_matches[0]

        strike = target.group(2).replace(",", "")

        try:

            if Decimal(strike) <= 0:
                continue

        except Exception:
            continue

        direction = (
            target.group(1) or ""
        ).lower()

        # Missing "No" could mean a YES selection
        # or an OCR omission. Never treat it as
        # a verified direction automatically.

        if direction == "no":
            side = "no"

        elif direction == "yes":
            side = "yes"

        else:
            side = "unknown"

        percentages = PERCENT_PATTERN.findall(
            block[target.end():]
        )

        percentage = None

        if len(percentages) == 1:

            value = float(percentages[0])

            if 0 <= value <= 100:
                percentage = value

        row = {
            "asset": asset,
            "side": side,
            "strike": strike,
            "percentage": percentage
        }

        if asset in legs:

            old = legs[asset]

            if (
                Decimal(old["strike"])
                != Decimal(strike)
                or old["side"] != side
            ):

                conflicts.add(asset)

        legs[asset] = row

    for asset in conflicts:
        legs.pop(asset, None)

    return {
        "recognized": True,
        "heading_detected": bool(heading),
        "total": total,
        "countdown": countdown,
        "window": window,
        "legs": legs,
        "conflicts": sorted(conflicts),
        "received": time.time()
    }


# ==========================================================
# MULTI-PASS OCR CONSENSUS
# ==========================================================

def read_image(path):

    results = []

    for mode in ("6", "11", "3"):

        try:

            output = subprocess.run(
                [
                    "tesseract",
                    str(path),
                    "stdout",
                    "--psm", mode
                ],
                capture_output=True,
                text=True,
                timeout=12,
                check=True
            )

            parsed = parse_picks(
                output.stdout
            )

            if parsed is not None:
                results.append(parsed)

        except Exception as exc:

            log(
                "OCR ERROR",
                error=type(exc).__name__
            )

    if not results:
        return None

    def consensus(field):

        values = {
            row[field]
            for row in results
            if row.get(field) is not None
        }

        if len(values) == 1:
            return next(iter(values))

        return None

    candidates = {}
    conflicts = set()

    for result in results:

        conflicts.update(
            result["conflicts"]
        )

        for asset, row in result["legs"].items():

            candidates.setdefault(
                asset, []
            ).append(row)

    legs = {}

    for asset, rows in candidates.items():

        strikes = {
            Decimal(row["strike"])
            for row in rows
        }

        if len(strikes) != 1:
            continue

        if asset in conflicts:
            continue

        row = dict(rows[0])

        directions = {
            item["side"]
            for item in rows
        }

        row["side"] = (
            next(iter(directions))
            if len(rows) >= 2
            and len(directions) == 1
            else "unknown"
        )

        percentages = {
            item["percentage"]
            for item in rows
            if item["percentage"] is not None
        }

        row["percentage"] = (
            next(iter(percentages))
            if len(percentages) == 1
            else None
        )

        row["ocr_confirmed"] = len(rows) >= 2

        legs[asset] = row

    return {
        "recognized": True,
        "total": consensus("total"),
        "countdown": consensus("countdown"),
        "window": consensus("window"),
        "legs": legs,
        "passes": len(results),
        "received": time.time()
    }


# ==========================================================
# SIMPLE GUARDIAN OUTPUT
# ==========================================================

def report(engine, chat, result):

    total = result["total"]
    legs = result["legs"]

    ranked = sorted(
        legs.values(),
        key=lambda row: (
            row["percentage"]
            if row["percentage"] is not None
            else 101
        )
    )

    lines = [
        "DOOM V13.2 | UNVERIFIED",
        "",
        f"Recognized: {len(legs)}/{total or '?'}"
    ]

    countdown = result.get("countdown")

    if countdown is not None:

        lines.append(
            f"Screenshot timer: "
            f"{countdown // 60}:"
            f"{countdown % 60:02d}"
        )

    window = result.get("window")

    if window:

        lines.append(
            f"Displayed expiry: {window}"
        )

    if ranked:

        weakest = ranked[0]

        if weakest["percentage"] is not None:

            lines.append(
                f"Weakest visible: "
                f"{weakest['asset']} "
                f"{weakest['percentage']:g}%"
            )

    if total and len(legs) < total:

        lines.append(
            f"Missing legs: {total - len(legs)}"
        )

    unknown = sum(
        row["side"] == "unknown"
        for row in legs.values()
    )

    if unknown:

        lines.append(
            f"Unverified directions: {unknown}"
        )

    lines.extend([
        "",
        "Live position not verified.",
        "Cash-out not verified.",
        "No automated trades."
    ])

    engine["send"](
        chat,
        "\n".join(lines)
    )


# ==========================================================
# TELEGRAM INTEGRATION
# ==========================================================

def install(engine, base):

    original = engine["handle"]

    def handle(message):

        chat = str(
            message.get("chat", {}).get("id", "")
        )

        if chat != str(engine["OWNER"]):
            return

        photos = message.get("photo", [])

        document = message.get("document", {})

        file_id = (
            photos[-1]["file_id"]
            if photos
            else document.get("file_id")
        )

        if not file_id:

            return original(message)

        try:

            with tempfile.TemporaryDirectory() as folder:

                path = Path(folder) / "position.jpg"

                engine["download_image"](
                    file_id, path
                )

                result = read_image(path)

            if result is None:

                engine["send"](
                    chat,
                    "UNVERIFIED | Screenshot "
                    "layout not recognized."
                )

                return

            report(engine, chat, result)

            # Screenshot-only selections must not
            # automatically replace a verified
            # active Guardian position.
            #
            # Existing /watch ticker monitoring
            # remains available through V13.

            log(
                "SCREENSHOT PROCESSED",
                recognized=len(result["legs"]),
                expected=result["total"],
                countdown=result["countdown"],
                passes=result["passes"],
                trading=False
            )

        except Exception as exc:

            log(
                "SCREENSHOT ERROR",
                error=type(exc).__name__
            )

            engine["send"](
                chat,
                "UNVERIFIED | Screenshot "
                "processing failed."
            )

    engine["handle"] = handle

    log(
        "SCREENSHOT FIX INSTALLED",
        heading_recovery=True,
        countdown_detection=True,
        strict_direction_check=True,
        shadow=True,
        trading=False
    )


# ==========================================================
# SCREENSHOT FIXTURE TEST
# ==========================================================

def self_test():

    # Transcribed OCR output from the uploaded
    # 11-market screenshot. Heading absent.

    sample = """
    BNB15 min 6:46
    8:30 PMET target Now $0.60
    $447.15 $447.75

    SOL 15 min
    Target Price: $57.4277 80%

    XRP 15 min
    Target Price: $0.7741 93%

    ZEC 15 min
    Target Price: $719.1924 64%

    BNB 15 min
    Target Price: $447.15 93%

    BTC 15 min
    Target Price: $47,186.83 96%

    DOGE 15 min
    Target Price: $0.0473702 96%

    11 MARKET COMBO
    $18 pays $61.69
    """

    result = parse_picks(sample)

    assert result is not None
    assert result["total"] == 11
    assert result["countdown"] == 406
    assert result["window"] == "8:30 PM ET"
    assert len(result["legs"]) == 6
    assert not result["heading_detected"]

    assert result["legs"]["ZEC"]["percentage"] == 64

    assert result["legs"]["BTC"]["strike"] == "47186.83"

    assert result["legs"]["DOGE"]["strike"] == "0.0473702"

    assert result["legs"]["BTC"]["side"] == "unknown"

    explicit_no = parse_picks("""
    Your picks
    HYPE 15 min
    No · Target Price: $59.7324 0.6%
    2 MARKET COMBO
    """)

    assert explicit_no["legs"]["HYPE"]["side"] == "no"

    log(
        "SCREENSHOT SELF TEST PASSED",
        visible_legs=6,
        expected_legs=11,
        missing_legs=5,
        countdown=406
    )


# ==========================================================
# OPTIONAL REAL IMAGE FIXTURE TEST
# ==========================================================

def fixture_test():

    directory = Path("/app/test-screenshots")

    if not directory.exists():

        log("REAL IMAGE FIXTURES MISSING")
        return

    for path in sorted(directory.iterdir())[:12]:

        if path.suffix.lower() not in (
            ".png", ".jpg", ".jpeg", ".webp"
        ):
            continue

        result = read_image(path)

        if result is None:

            log(
                "FIXTURE UNRECOGNIZED",
                file=path.name
            )

            continue

        log(
            "FIXTURE RESULT",
            file=path.name,
            total=result["total"],
            recognized=len(result["legs"]),
            countdown=result["countdown"],
            window=result["window"]
        )


# ==========================================================
# START EXISTING DOOM ENGINE
# ==========================================================

def main():

    self_test()

    fixture_test()

    with urllib.request.urlopen(
        BASE_URL,
        timeout=40
    ) as response:

        source = response.read().decode("utf-8")

    base = {
        "__name__": "doom_v131_base",
        "__file__": "/app/doom.py"
    }

    exec(
        compile(
            source,
            "doom_v131_base.py",
            "exec"
        ),
        base
    )

    # Replace the V13.1 screenshot installer
    # while preserving the existing scanner
    # and Guardian engine.

    base["install"] = install

    log(
        "STARTUP",
        shadow=True,
        trading=False
    )

    base["main"]()


if __name__ == "__main__":

    main()
