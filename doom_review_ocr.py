
import re
import sys
import time
import json
import tempfile
import subprocess

import numpy as np

from pathlib import Path
from PIL import Image, ImageOps
from rapidocr_onnxruntime import RapidOCR

VERSION = "DOOM PRICE READER V14.2"
ENGINE = None

ASSETS = (
    "BTC|ETH|SOL|XRP|DOGE|BNB|HYPE|"
    "NEAR|ZEC|ADA|AVAX|LTC|BRENT|"
    "WTI|NATGAS|GOLD|SILVER|COPPER"
)

HEADER = re.compile(
    rf"\b({ASSETS})\s*15\s*min\b",
    re.I
)

PRICE = r"\d[\d,]*(?:\.\d+)?"

TARGET = re.compile(
    rf"^[ \t]*Target(?:[ \t]+Price)?"
    rf"[ \t]*:?[ \t]*\$[ \t]*({PRICE})",
    re.I | re.M
)

EXPIRY = re.compile(
    r"\b(1[0-2]|0?[1-9]):([0-5]\d)"
    r"\s*(AM|PM)\s*(?:ET|EST|EDT)\b",
    re.I
)

COUNT = re.compile(
    r"Combo\s*[·•:.-]?\s*(\d+)\s*picks"
    r"|(\d+)\s*MARKET\s*COMBO",
    re.I
)

PERCENT = re.compile(
    r"(?<![A-Za-z0-9.])"
    r"(\d+(?:\.\d+)?)\s*%"
)


def log(*args):
    print(VERSION, *args, flush=True)


def engine():
    global ENGINE

    if ENGINE is None:
        ENGINE = RapidOCR()

    return ENGINE


def normalize(text):
    return (
        text.replace("：", ":")
        .replace("％", "%")
        .replace("＄", "$")
        .replace("−", "-")
        .replace("—", "-")
        .replace("–", "-")
        .replace("•", "·")
        .replace("\u00a0", " ")
    )


def neural_text(image):

    rgb = np.asarray(image.convert("RGB"))

    bgr = np.ascontiguousarray(
        rgb[:, :, ::-1]
    )

    items, _ = engine()(bgr)

    boxes = []

    for item in items or []:

        points, text, confidence = item

        if float(confidence) < 0.55:
            continue

        points = np.asarray(points)

        boxes.append({
            "x": float(points[:, 0].min()),
            "y": float(points[:, 1].mean()),
            "h": float(
                points[:, 1].max()
                - points[:, 1].min()
            ),
            "text": normalize(text)
        })

    boxes.sort(key=lambda box: box["y"])

    rows = []

    for box in boxes:

        matched = None

        for row in reversed(rows):

            tolerance = max(
                4,
                min(row["h"], box["h"]) * 0.55
            )

            if abs(row["y"] - box["y"]) <= tolerance:
                matched = row
                break

        if matched is None:

            rows.append({
                "y": box["y"],
                "h": box["h"],
                "items": [box]
            })

        else:

            matched["items"].append(box)

    lines = []

    for row in rows:

        ordered = sorted(
            row["items"],
            key=lambda box: box["x"]
        )

        lines.append(
            "   ".join(
                box["text"] for box in ordered
            )
        )

    return "\n".join(lines)


def backup_text(image):

    try:

        with tempfile.TemporaryDirectory() as folder:

            path = Path(folder) / "screen.png"

            ImageOps.autocontrast(
                ImageOps.grayscale(image)
            ).save(path)

            result = subprocess.run(
                [
                    "tesseract",
                    str(path),
                    "stdout",
                    "--psm", "6"
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=True
            )

            return normalize(result.stdout)

    except Exception as exc:

        log("BACKUP OCR ERROR", type(exc).__name__)

        return ""


def clean_price(value):

    if not value:
        return None

    value = re.sub(r"[$,\s]", "", str(value))

    try:

        if float(value) > 0:
            return value

    except ValueError:
        pass

    return None


def extract_prices(block):

    block = normalize(block)

    strike = None
    current = None
    expiry = None

    pending = bool(
        re.search(r"\bTBD\b", block, re.I)
    )

    matches = list(EXPIRY.finditer(block))

    if len(matches) == 1:

        match = matches[0]

        expiry = (
            f"{int(match.group(1))}:"
            f"{match.group(2)} "
            f"{match.group(3).upper()} ET"
        )

        header = block[match.end():]

        # Stop before the chart and its axis prices.

        header = re.split(
            r"(?im)^\s*TARGET\s*[▲△▼]?\s*$",
            header,
            maxsplit=1
        )[0]

        header = re.split(
            r"(?i)\b(?:UP|DOWN)\s*[·:|.-]*"
            r"\s*\d+(?:\.\d+)?\s*%",
            header,
            maxsplit=1
        )[0]

        lines = header.splitlines()

        # Original same-line price recognition.

        for line in lines[:5]:

            if re.search(r"\bNow\b", line, re.I):
                continue

            if re.search(r"\bTARGET\b", line, re.I):
                break

            if not re.match(r"^\s*\$", line):
                continue

            values = re.findall(
                rf"\$\s*({PRICE})",
                line
            )

            if len(values) == 2:

                strike = clean_price(values[0])
                current = clean_price(values[1])

                break

        # New multiline price recognition.

        if strike is None and not pending:

            now = re.search(
                r"(?i)\bNow\b",
                header
            )

            if now:

                before = header[:now.start()]

                after = header[now.end():]

                left = re.findall(
                    rf"\$\s*({PRICE})",
                    before
                )

                # Ignore the signed change on
                # the Now heading.

                tail = after.splitlines()[1:5]

                values = []

                for line in tail:

                    line = line.strip()

                    if not line:
                        continue

                    if not re.fullmatch(
                        rf"\$?\s*{PRICE}"
                        rf"(?:\s+\$?\s*{PRICE})?",
                        line
                    ):
                        break

                    values.extend(
                        re.findall(PRICE, line)
                    )

                if len(left) == 1 and len(values) == 1:

                    strike = clean_price(left[0])
                    current = clean_price(values[0])

                elif not left and len(values) == 2:

                    if all("." in v for v in values):

                        strike = clean_price(values[0])
                        current = clean_price(values[1])

        # Target explicitly followed by a price.

        if strike is None:

            direct = re.search(
                rf"(?i)\btarget\s*[: ]*\$"
                rf"\s*({PRICE})",
                header
            )

            if direct:
                strike = clean_price(direct.group(1))

    # Explicit combo-card targets.

    if strike is None:

        explicit = {
            clean_price(value)
            for value in TARGET.findall(block)
        }

        explicit.discard(None)

        if len(explicit) == 1:
            strike = next(iter(explicit))

    if pending:
        strike = None

    return strike, current, expiry, pending


def parse(text):

    text = normalize(text)

    count = COUNT.search(text)

    total = (
        int(count.group(1) or count.group(2))
        if count else None
    )

    if total is not None and not 2 <= total <= 21:
        total = None

    headers = list(HEADER.finditer(text))

    legs = {}
    conflicts = set()

    for index, header in enumerate(headers):

        asset = header.group(1).upper()

        end = (
            headers[index + 1].start()
            if index + 1 < len(headers)
            else len(text)
        )

        block = text[header.end():end]

        strike, current, expiry, pending = (
            extract_prices(block)
        )

        percentages = [
            float(value)
            for value in PERCENT.findall(block)
            if 0 <= float(value) <= 100
        ]

        percentage = None
        pair = None

        if len(percentages) == 1:
            percentage = percentages[0]

        elif len(percentages) == 2:

            if abs(sum(percentages) - 100) <= 2:
                pair = percentages

        if asset in legs:

            old = legs[asset]

            if (
                old["strike"] != strike
                or old["expiry"] != expiry
            ):
                conflicts.add(asset)

        legs[asset] = {
            "asset": asset,
            "strike": strike,
            "current": current,
            "expiry": expiry,
            "percentage": percentage,
            "displayed_pair": pair,
            "pending": pending,
            "side": "unknown"
        }

    for asset in conflicts:
        legs.pop(asset, None)

    if not legs:
        return None

    return {
        "total": total,
        "legs": legs,
        "source": "LOCAL_VISION",
        "owned_position": False,
        "review_only": True,
        "signal": "UNVERIFIED",
        "received": time.time()
    }


def score(result):

    if not result:
        return -1

    return sum(
        1
        + int(row["strike"] is not None)
        + int(row["current"] is not None)
        + int(row["expiry"] is not None)
        + int(row["pending"])
        for row in result["legs"].values()
    )


def read_review(path):

    started = time.monotonic()

    with Image.open(path) as original:

        image = ImageOps.exif_transpose(
            original
        ).convert("RGB")

    image.thumbnail((1600, 3200))

    candidates = []

    def collect(text):

        result = parse(text)

        if result:
            candidates.append(result)

        return result

    try:

        result = collect(neural_text(image))

        complete = bool(
            result and all(
                row["strike"] or row["pending"]
                for row in result["legs"].values()
            )
        )

        if not complete:

            collect(backup_text(image))

            width, height = image.size

            for left, right in (
                (0, width // 2),
                (width // 2, width)
            ):

                if time.monotonic() - started > 30:
                    break

                crop = image.crop(
                    (left, 0, right, height)
                )

                collect(neural_text(crop))

    except Exception as exc:

        log("NEURAL ERROR", type(exc).__name__)

    if not candidates:

        collect(backup_text(image))

    if not candidates:

        log("NO RECOGNIZED MARKETS")

        return None

    result = max(candidates, key=score)

    for asset, row in result["legs"].items():

        strikes = {
            candidate["legs"][asset]["strike"]
            for candidate in candidates
            if asset in candidate["legs"]
            and candidate["legs"][asset]["strike"]
        }

        if len(strikes) > 1:
            row["strike"] = None

        log(
            "MARKET",
            asset,
            "TARGET", row["strike"],
            "CURRENT", row["current"],
            "EXPIRY", row["expiry"]
        )

    log(
        "RECOGNIZED",
        len(result["legs"]),
        "TARGETS",
        sum(
            bool(row["strike"])
            for row in result["legs"].values()
        ),
        "SECONDS",
        round(time.monotonic() - started, 2)
    )

    return result


def format_beta(result):

    if not result:

        return (
            "UNVERIFIED\n"
            "No identifiable market."
        )

    legs = result["legs"]

    pending = [
        asset
        for asset, row in legs.items()
        if row["pending"]
    ]

    if pending:

        return (
            "WAIT\nTarget pending: "
            + ", ".join(pending)
        )

    lines = [
        VERSION,
        "UNVERIFIED POSITION",
        f"Markets recognized: {len(legs)}"
    ]

    for asset, row in legs.items():

        lines.append(f"\n{asset}")

        lines.append(
            "Target: "
            + (
                "$" + row["strike"]
                if row["strike"]
                else "Unknown"
            )
        )

        if row["current"]:

            lines.append(
                "Displayed now: $" + row["current"]
            )

        if row["expiry"]:

            lines.append(
                "Displayed expiry: " + row["expiry"]
            )

        if row["displayed_pair"]:

            first, second = row["displayed_pair"]

            lines.append(
                f"Displayed: {first:g}% / {second:g}%"
            )

    lines.append("\nNo owned position verified.")

    return "\n".join(lines)


def self_test():

    eth = parse("""
ETH 15 min 5:50
6:00 PM ET target Now -$1.61
$1,469.37 $1,467.76
TARGET
Up 9.1%
Down 90.9%
""")

    assert eth["legs"]["ETH"]["strike"] == "1469.37"

    assert eth["legs"]["ETH"]["current"] == "1467.76"

    zec = parse("""
ZEC 15 min 11:52
6:15 PM ET target Now -$3.3359
$726.5334
$723.1975
TARGET
$724.0000
$723.8000
Up 5.6%
Down 94.4%
""")

    assert zec["legs"]["ZEC"]["strike"] == "726.5334"

    assert zec["legs"]["ZEC"]["current"] == "723.1975"

    btc = parse("""
BTC 15 min
11:30 PM ET target Now -$35.99
$47,477.42 $47,441.43
TARGET
$47,448
""")

    assert btc["legs"]["BTC"]["strike"] == "47477.42"

    chart_only = parse("""
BTC 15 min
11:30 PM ET
TARGET
$47,448
$47,446
""")

    assert chart_only["legs"]["BTC"]["strike"] is None

    pending = parse("""
BTC 15 min
11:00 PM ET
TBD
Now $47,487.10
50%
50%
""")

    assert pending["legs"]["BTC"]["strike"] is None

    assert "WAIT" in format_beta(pending)

    review = parse("""
Combo 3 picks
DOGE 15 min
Target Price: $0.0476698
91%
HYPE 15 min
Target Price: $59.2622
55%
BNB 15 min
Target Price: $447.45
97%
""")

    assert review["total"] == 3

    assert len(review["legs"]) == 3

    assert review["legs"]["DOGE"]["strike"] == "0.0476698"

    engine()

    log("ETH REGRESSION TEST PASSED")
    log("ZEC REGRESSION TEST PASSED")
    log("BTC REGRESSION TEST PASSED")
    log("SELF TEST PASSED")


if __name__ == "__main__":

    if "--self-test" in sys.argv:

        self_test()

    elif len(sys.argv) > 1:

        result = read_review(sys.argv[1])

        print(json.dumps(result, indent=2))

        print(format_beta(result))
