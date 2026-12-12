
import re
import sys
import json
import time
import tempfile
import subprocess

from pathlib import Path

import numpy as np

from PIL import Image, ImageOps, ImageDraw
from rapidocr_onnxruntime import RapidOCR
from doom_review import parse_review

VERSION = "DOOM LOCAL VISION V1"

ENGINE = None


def log(event, *details):

    print(
        VERSION,
        event,
        *details,
        flush=True
    )


def get_engine():

    global ENGINE

    if ENGINE is None:

        ENGINE = RapidOCR()

        log("NEURAL ENGINE READY")

    return ENGINE


def normalize_text(text):

    text = text.replace("：", ":")
    text = text.replace("％", "%")
    text = text.replace("＄", "$")

    text = re.sub(
        r"(?i)Target\s*Price\s*:",
        "Target Price:",
        text
    )

    text = re.sub(
        r"(?i)Combo\s*[·•:.\-]?\s*(\d+)\s*picks",
        r"Combo · \1 picks",
        text
    )

    return text


def prepare_image(path):

    with Image.open(path) as image:

        image = ImageOps.exif_transpose(
            image
        ).convert("RGB")

        width, height = image.size

        scale = min(
            1800 / width,
            3600 / height,
            3.0
        )

        if abs(scale - 1) > 0.05:

            image = image.resize(
                (
                    max(1, int(width * scale)),
                    max(1, int(height * scale))
                ),
                Image.Resampling.LANCZOS
            )

        return image


def reconstruct_lines(items):

    boxes = []

    for item in items or []:

        if len(item) < 3:
            continue

        points, text, confidence = item

        if float(confidence) < 0.55:
            continue

        if not text.strip():
            continue

        points = np.asarray(
            points,
            dtype=float
        )

        left = float(points[:, 0].min())
        top = float(points[:, 1].min())
        bottom = float(points[:, 1].max())

        boxes.append({
            "x": left,
            "y": (top + bottom) / 2,
            "height": max(1, bottom - top),
            "text": text.strip()
        })

    if not boxes:
        return ""

    boxes.sort(
        key=lambda item: item["y"]
    )

    rows = []

    for box in boxes:

        match = None

        for row in reversed(rows[-4:]):

            tolerance = max(
                5,
                min(
                    row["height"],
                    box["height"]
                ) * 0.55
            )

            if abs(
                row["y"] - box["y"]
            ) <= tolerance:

                match = row
                break

        if match is None:

            rows.append({
                "y": box["y"],
                "height": box["height"],
                "items": [box]
            })

        else:

            match["items"].append(box)

    lines = []

    for row in sorted(
        rows,
        key=lambda item: item["y"]
    ):

        ordered = sorted(
            row["items"],
            key=lambda item: item["x"]
        )

        lines.append(
            " ".join(
                item["text"]
                for item in ordered
            )
        )

    return normalize_text(
        "\n".join(lines)
    )


def neural_read(image):

    engine = get_engine()

    rgb = np.asarray(image)

    bgr = np.ascontiguousarray(
        rgb[:, :, ::-1]
    )

    result, elapsed = engine(bgr)

    return reconstruct_lines(result)


def tesseract_read(image, mode):

    try:

        with tempfile.TemporaryDirectory() as folder:

            path = Path(folder) / "ocr.png"

            image.save(path)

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

        return normalize_text(
            result.stdout
        )

    except Exception as exc:

        log(
            "BACKUP ERROR",
            type(exc).__name__
        )

        return ""


def parse_candidate(text, source):

    if not text:
        return None

    result = parse_review(text)

    if not result:
        return None

    total = result.get("total")
    legs = result.get("legs", {})

    if type(total) is not int:
        return None

    if not 2 <= total <= 21:
        return None

    if not legs or len(legs) > total:
        return None

    result["source"] = source
    result["owned_position"] = False
    result["review_only"] = True
    result["signal"] = "UNVERIFIED"
    result["received"] = time.time()

    return result


def select_reading(readings):

    if not readings:
        return None

    totals = {
        result["total"]
        for result in readings
    }

    if len(totals) != 1:

        log("CONFLICTING COMBO COUNTS")

        return None

    best = max(
        readings,
        key=lambda result: (
            len(result["legs"]),
            sum(
                row.get("percentage") is not None
                for row in result["legs"].values()
            )
        )
    )

    conflicts = set()

    for asset, row in best["legs"].items():

        for other in readings:

            candidate = other["legs"].get(
                asset
            )

            if not candidate:
                continue

            if candidate["strike"] != row["strike"]:

                conflicts.add(asset)

            first = row.get("percentage")
            second = candidate.get("percentage")

            if (
                first is not None
                and second is not None
                and first != second
            ):

                row["percentage"] = None

    for asset in conflicts:

        best["legs"].pop(asset, None)

    if not best["legs"]:
        return None

    return best


def read_review(path):

    started = time.monotonic()

    try:

        image = prepare_image(path)

    except Exception as exc:

        log(
            "IMAGE ERROR",
            type(exc).__name__
        )

        return None

    readings = []

    try:

        text = neural_read(image)

        result = parse_candidate(
            text,
            "LOCAL_VISION"
        )

        if result:

            readings.append(result)

            log(
                "NEURAL RECOGNITION",
                len(result["legs"]),
                "/",
                result["total"]
            )

            if (
                len(result["legs"])
                == result["total"]
                and all(
                    row.get("percentage") is not None
                    for row in result["legs"].values()
                )
            ):

                log(
                    "LOCAL VISION SUCCESS",
                    round(
                        time.monotonic() - started,
                        2
                    )
                )

                return result

    except Exception as exc:

        log(
            "NEURAL ERROR",
            type(exc).__name__
        )

    gray = ImageOps.grayscale(image)

    enhanced = ImageOps.autocontrast(
        gray
    )

    for candidate_image, mode in (
        (enhanced, 6),
        (ImageOps.invert(enhanced), 6),
        (enhanced, 11)
    ):

        if time.monotonic() - started > 35:
            break

        text = tesseract_read(
            candidate_image,
            mode
        )

        result = parse_candidate(
            text,
            "OCR_FALLBACK"
        )

        if result:

            readings.append(result)

    result = select_reading(readings)

    if result:

        log(
            "LOCAL READER SUCCESS",
            result["source"],
            len(result["legs"]),
            "/",
            result["total"]
        )

    else:

        log("NO VERIFIED IMAGE DATA")

    return result


def self_test():

    sample = """
Combo · 3 picks
DOGE 15 min
Target Price: $0.0474784 20%
HYPE 15 min
Target Price: $59.5438 16%
SOL 15 min
Target Price: $57.4670 23%
"""

    result = parse_candidate(
        sample,
        "LOCAL_VISION"
    )

    assert result is not None
    assert result["total"] == 3
    assert len(result["legs"]) == 3

    assert (
        result["legs"]["HYPE"]["percentage"]
        == 16
    )

    assert not result["owned_position"]

    image = Image.new(
        "RGB",
        (400, 100),
        "white"
    )

    draw = ImageDraw.Draw(image)

    draw.text(
        (20, 20),
        "DOOM 123",
        fill="black"
    )

    image = image.resize(
        (1200, 300)
    )

    neural_read(image)

    log("LOCAL VISION SELF TEST PASSED")


if __name__ == "__main__":

    if "--self-test" in sys.argv:

        self_test()

    elif len(sys.argv) > 1:

        print(
            json.dumps(
                read_review(sys.argv[1]),
                indent=2
            )
        )
