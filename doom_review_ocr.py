import re
import tempfile
import subprocess

from pathlib import Path

from doom_review import parse_review

VERSION = "DOOM REVIEW OCR"


def run_ocr(path, mode):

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
        timeout=15,
        check=True
    )

    return result.stdout


def read_review(path):

    from PIL import Image

    with Image.open(path) as image:

        width, height = image.size

        heading = image.crop((
            int(width * 0.25),
            int(height * 0.065),
            int(width * 0.75),
            int(height * 0.11)
        ))

        with tempfile.TemporaryDirectory() as folder:

            crop_path = Path(folder) / "heading.png"

            heading.save(crop_path)

            heading_text = run_ocr(
                crop_path,
                7
            )

    match = re.search(
        r"(?i)Combo\s*[-·•:.]?\s*"
        r"(\d{1,2})\s*picks",
        heading_text
    )

    if not match:
        return None

    total = int(match.group(1))

    if not 2 <= total <= 21:
        return None

    body = run_ocr(path, 6)

    result = parse_review(
        f"Combo - {total} picks\n" + body
    )

    if result is None:
        return None

    if len(result["legs"]) > total:
        return None

    result["heading_verified"] = True
    result["review_only"] = True
    result["owned_position"] = False
    result["signal"] = "UNVERIFIED"

    return result


if __name__ == "__main__":

    import sys
    import json

    if len(sys.argv) != 2:
        raise SystemExit(
            "Usage: python doom_review_ocr.py IMAGE"
        )

    print(
        json.dumps(
            read_review(sys.argv[1]),
            indent=2
        )
    )
