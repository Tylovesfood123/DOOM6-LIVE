# ==========================================================
# DOOM V13.2 - REPAIRED SCREENSHOT GUARDIAN
# Direct V13 integration
# Automatic screenshot recognition
# Shadow mode only
# No automated trading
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

VERSION = "DOOM V13.2 REPAIRED"

BASE_URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    "doom-v13-stay-exit/doom.py"
)

os.environ["DOOM_SHADOW_MODE"] = "1"
os.environ["DOOM_V13_LIVE"] = "0"
os.environ["DOOM_UNIFIED_LIVE"] = "0"

ASSETS = {
    "BTC", "ETH", "SOL", "XRP",
    "DOGE", "BNB", "HYPE", "NEAR",
    "ZEC", "ADA", "AVAX", "LTC",
    "GOLD", "SILVER", "WTI",
    "BRENT", "NATGAS", "COPPER"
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

COMBO = re.compile(
    r"(?i)\b(\d{1,2})\s*MARKET\s*COMBO\b"
)

HEADING = re.compile(
    r"(?i)Your\s+picks"
)

HEADER = re.compile(
    r"(?im)^[ \t]*([A-Z][A-Z0-9 /]{1,30}?)"
    r"[ \t]*15[ \t]*min\b"
)

TARGET = re.compile(
    r"(?im)^[ \t]*"
    r"(?:(No|Yes)[ \t]*[·•.:|-]?[ \t]*)?"
    r"Target[ \t]+Price[ \t]*:[ \t]*\$?[ \t]*"
    r"(\d[\d,]*(?:\.\d+)?)"
)

PERCENT = re.compile(
    r"(\d+(?:\.\d+)?)\s*%"
)


def log(event, **data):

    print(
        VERSION,
        event,
        json.dumps(data, default=str),
        flush=True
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


def extract_countdown(text):

    values = set()

    for match in re.finditer(
        r"15\s*min\s+(\d{1,2}):([0-5]\d)\b",
        text,
        re.I
    ):

        seconds = (
            int(match.group(1)) * 60
            + int(match.group(2))
        )

        if 0 < seconds <= 900:
            values.add(seconds)

    return (
        next(iter(values))
        if len(values) == 1
        else None
    )


def extract_window(text):

    values = set()

    for match in re.finditer(
        r"(?i)\b(\d{1,2}):([0-5]\d)"
        r"\s*(AM|PM)\s*ET\s*target",
        text
    ):

        hour = int(match.group(1))
        minute = int(match.group(2))
        period = match.group(3).upper()

        if 1 <= hour <= 12:

            values.add(
                f"{hour}:{minute:02d} {period} ET"
            )

    return (
        next(iter(values))
        if len(values) == 1
        else None
    )


# ==========================================================
# AUTOMATIC COMBO PARSER
# ==========================================================

def parse_picks(text):

    text = text.replace("−", "-")
    text = text.replace("PMET", "PM ET")
    text = text.replace("AMET", "AM ET")

    heading = HEADING.search(text)

    totals = {
        int(match.group(1))
        for match in COMBO.finditer(text)
    }

    total = (
        next(iter(totals))
        if len(totals) == 1
        else None
    )

    if total is not None:

        if not 2 <= total <= 21:
            total = None

    countdown = extract_countdown(text)
    window = extract_window(text)

    # Recover screenshot layout when
    # Tesseract misses the heading.

    if not heading:

        if (
            total is None
            or len(TARGET.findall(text)) < 2
        ):
            return None

    body = (
        text[heading.end():]
        if heading
        else text
    )

    combo = COMBO.search(body)

    if combo:
        body = body[:combo.start()]

    headers = list(
        HEADER.finditer(body)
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

        targets = list(
            TARGET.finditer(block)
        )

        if len(targets) != 1:
            continue

        target = targets[0]

        strike = target.group(2).replace(
            ",", ""
        )

        try:

            if Decimal(strike) <= 0:
                continue

        except Exception:
            continue

        direction = (
            target.group(1) or ""
        ).lower()

        # Missing direction is not verified.

        side = (
            direction
            if direction in ("yes", "no")
            else "unknown"
        )

        percentages = PERCENT.findall(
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

            previous = legs[asset]

            if (
                Decimal(previous["strike"])
                != Decimal(strike)
                or previous["side"] != side
            ):

                conflicts.add(asset)

        legs[asset] = row

    for asset in conflicts:
        legs.pop(asset, None)

    return {
        "total": total,
        "countdown": countdown,
        "window": window,
        "heading_detected": bool(heading),
        "legs": legs,
        "conflicts": sorted(conflicts)
    }


# ==========================================================
# OCR ENGINE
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

        return (
            next(iter(values))
            if len(values) == 1
            else None
        )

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
        "total": consensus("total"),
        "countdown": consensus("countdown"),
        "window": consensus("window"),
        "legs": legs,
        "passes": len(results),
        "received": time.time()
    }


# ==========================================================
# SCREENSHOT REPORT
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

    timer = result.get("countdown")

    if timer is not None:

        lines.append(
            f"Screenshot timer: "
            f"{timer // 60}:"
            f"{timer % 60:02d}"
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
                f"Lowest displayed percentage: "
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
        "Live position: UNVERIFIED",
        "Cash-out: UNVERIFIED",
        "No automated trades."
    ])

    engine["send"](
        chat,
        "\n".join(lines)
    )


# ==========================================================
# TELEGRAM SCREENSHOT INTEGRATION
# ==========================================================

def install_reader(engine):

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
                    file_id,
                    path
                )

                result = read_image(path)

            if result is None:

                engine["send"](
                    chat,
                    "UNVERIFIED | Screenshot "
                    "layout not recognized."
                )

                return

            report(
                engine,
                chat,
                result
            )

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
        "SCREENSHOT READER INSTALLED",
        heading_recovery=True,
        countdown_detection=True,
        strict_direction_check=True,
        shadow=True,
        trading=False
    )

    return engine


# ==========================================================
# REGRESSION TEST
# ==========================================================

def self_test():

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
    """

    result = parse_picks(sample)

    assert result is not None
    assert result["total"] == 11
    assert result["countdown"] == 406
    assert result["window"] == "8:30 PM ET"
    assert len(result["legs"]) == 6

    assert result["legs"]["ZEC"]["percentage"] == 64

    assert result["legs"]["BTC"]["strike"] == "47186.83"

    assert result["legs"]["BTC"]["side"] == "unknown"

    explicit = parse_picks("""
    Your picks
    HYPE 15 min
    No · Target Price: $59.7324 0.6%
    2 MARKET COMBO
    """)

    assert explicit["legs"]["HYPE"]["side"] == "no"

    log(
        "SCREENSHOT SELF TEST PASSED",
        recognized=6,
        expected=11,
        missing=5,
        countdown=406
    )


# ==========================================================
# REAL IMAGE TEST FIXTURES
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
            recognized=len(result["legs"]),
            expected=result["total"],
            countdown=result["countdown"]
        )


# ==========================================================
# REPAIRED DIRECT V13 GUARDIAN BOOT
# ==========================================================

def main():

    self_test()
    fixture_test()

    with urllib.request.urlopen(
        BASE_URL,
        timeout=40
    ) as response:

        source = response.read().decode("utf-8")

    # Validate the expected base before executing.

    if "def install_guardian(" not in source:

        raise RuntimeError(
            "Unexpected Guardian base source"
        )

    base = {
        "__name__": "doom_v13_base",
        "__file__": "/app/doom.py"
    }

    exec(
        compile(
            source,
            "doom_v13_base.py",
            "exec"
        ),
        base
    )

    original_install = base["install_guardian"]

    def upgraded_install(engine, legacy):

        engine = original_install(
            engine,
            legacy
        )

        return install_reader(engine)

    base["install_guardian"] = upgraded_install

    log(
        "REPAIRED STARTUP",
        direct_v13=True,
        v131_dependency=False,
        shadow=True,
        trading=False
    )

    base["main"]()


if __name__ == "__main__":

    main()
