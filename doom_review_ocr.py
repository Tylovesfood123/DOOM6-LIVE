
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

VERSION = "DOOM CONSOLIDATED BETA"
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

TARGET = re.compile(
    r"\bTarget(?:\s+Price)?"
    r"\s*:?\s*\$?\s*"
    r"(\d[\d,]*(?:\.\d+)?)",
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
    )


def neural_text(image):

    rgb = np.asarray(
        image.convert("RGB")
    )

    bgr = np.ascontiguousarray(
        rgb[:, :, ::-1]
    )

    items, _ = engine()(bgr)

    boxes = []

    for item in items or []:

        points, text, score = item

        if float(score) < 0.55:
            continue

        points = np.asarray(points)

        boxes.append((
            float(points[:, 1].mean()),
            float(points[:, 0].min()),
            text
        ))

    boxes.sort(
        key=lambda item: (
            item[0],
            item[1]
        )
    )

    return normalize(
        "\n".join(
            item[2] for item in boxes
        )
    )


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
                    "--psm",
                    "6"
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=True
            )

            return normalize(result.stdout)

    except Exception:
        return ""


def parse(text):

    text = normalize(text)

    count = COUNT.search(text)

    total = (
        int(count.group(1) or count.group(2))
        if count else None
    )

    if total is not None:
        if not 2 <= total <= 21:
            total = None

    headers = list(
        HEADER.finditer(text)
    )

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

        targets = list(
            TARGET.finditer(block)
        )

        pending = bool(
            re.search(
                r"\bTBD\b",
                block,
                re.I
            )
        )

        strike = None

        if len(targets) == 1:

            strike = targets[0].group(1)
            strike = strike.replace(",", "")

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

            if legs[asset]["strike"] != strike:
                conflicts.add(asset)

        legs[asset] = {
            "asset": asset,
            "strike": strike,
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
        + int(row["pending"])
        for row in result["legs"].values()
    )


def read_review(path):

    started = time.monotonic()

    with Image.open(path) as original:

        image = ImageOps.exif_transpose(
            original
        ).convert("RGB")

    image.thumbnail((1400, 2800))

    candidates = []

    try:

        result = parse(
            neural_text(image)
        )

        if result:
            candidates.append(result)

        # Separate two-column market cards.
        # Do not combine unrelated readings.

        width, height = image.size

        for left, right in (
            (0, width // 2),
            (width // 2, width)
        ):

            if time.monotonic() - started > 20:
                break

            crop = image.crop(
                (left, 0, right, height)
            )

            result = parse(
                neural_text(crop)
            )

            if result:
                candidates.append(result)

    except Exception as exc:

        log(
            "NEURAL ERROR",
            type(exc).__name__
        )

    if not candidates:

        result = parse(
            backup_text(image)
        )

        if result:

            result["source"] = "OCR_FALLBACK"
            candidates.append(result)

    if not candidates:

        log("NO RECOGNIZED MARKETS")

        return None

    result = max(
        candidates,
        key=score
    )

    log(
        "RECOGNIZED",
        len(result["legs"]),
        "MARKETS",
        "SECONDS",
        round(time.monotonic() - started, 2)
    )

    return result


def format_beta(result):

    if not result:

        return (
            "⚪ UNVERIFIED\n"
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
            "🟡 WAIT\n"
            "Target price pending: "
            + ", ".join(pending)
        )

    lines = [
        "⚪ UNVERIFIED",
        "Markets recognized: "
        + str(len(legs))
    ]

    for asset, row in legs.items():

        strike = row["strike"]

        if strike:

            lines.append(
                f"{asset}: ${strike}"
            )

        else:

            lines.append(
                f"{asset}: Target unknown"
            )

    lines.append(
        "Position and expiry not verified."
    )

    return "\n".join(lines)


def self_test():

    sample = """
BTC 15 min
11:00 PM ET
TBD
Now $47,487.10
50%
50%
ETH 15 min
TBD
Now $1,457.37
53%
47%
"""

    result = parse(sample)

    assert result
    assert len(result["legs"]) == 2
    assert result["legs"]["BTC"]["pending"]
    assert result["legs"]["BTC"]["strike"] is None
    assert "WAIT" in format_beta(result)

    review = """
Combo · 3 picks
DOGE 15 min
Target Price: $0.0476698
91%
HYPE 15 min
Target Price: $59.2622
55%
BNB 15 min
Target Price: $447.45
97%
"""

    result = parse(review)

    assert result["total"] == 3
    assert len(result["legs"]) == 3

    assert (
        result["legs"]["DOGE"]["strike"]
        == "0.0476698"
    )

    assert not result["owned_position"]

    engine()

    log("SELF TEST PASSED")


if __name__ == "__main__":

    if "--self-test" in sys.argv:

        self_test()

    elif len(sys.argv) > 1:

        result = read_review(sys.argv[1])

        print(
            json.dumps(result, indent=2)
        )

        print(format_beta(result))
