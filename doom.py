# ==========================================================
# DOOM PRODUCTION BETA
# Existing Telegram bot + screenshot reader
# No automated trading
# ==========================================================

import os
import json
import time
import tempfile
import urllib.request

from pathlib import Path

from doom_review import (
    merge_review,
    review_report,
    self_test
)

from doom_review_ocr import read_review

VERSION = "DOOM PRODUCTION BETA"

BASE_PIN = (
    "46fa5f95f773326585a9360afe6d51e425fde939"
)

BASE_URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    + BASE_PIN + "/doom.py"
)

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


def log(event, **data):

    print(
        VERSION,
        event,
        json.dumps(data, default=str),
        flush=True
    )


def install_screenshot_handler(engine):

    original = engine["handle"]

    def handle(message):

        chat = str(
            message.get("chat", {}).get("id", "")
        )

        if chat != str(engine["OWNER"]):
            return

        photos = message.get("photo", [])
        document = message.get("document", {})

        file_id = None

        if photos:
            file_id = photos[-1]["file_id"]

        elif document.get(
            "mime_type", ""
        ).startswith("image/"):

            file_id = document.get("file_id")

        if not file_id:
            return original(message)

        received = message.get("date")

        if not isinstance(received, (int, float)):

            engine["send"](
                chat,
                "DOOM | UNVERIFIED\n"
                "Missing timestamp."
            )

            return

        if not -5 <= time.time() - received <= 30:

            engine["send"](
                chat,
                "DOOM | UNVERIFIED\n"
                "Screenshot message is stale."
            )

            return

        try:

            with tempfile.TemporaryDirectory() as folder:

                path = Path(folder) / "screenshot.jpg"

                engine["download_image"](
                    file_id,
                    path
                )

                result = read_review(path)

            if not result:

                engine["send"](
                    chat,
                    "DOOM | UNVERIFIED\n"
                    "Position details not confirmed."
                )

                return

            session = merge_review(chat, result)

            engine["send"](
                chat,
                review_report(session)
            )

            log(
                "SCREENSHOT PROCESSED",
                recognized=len(session["legs"]),
                total=session["total"],
                live=LIVE,
                trading=False
            )

        except Exception as exc:

            log(
                "SCREENSHOT ERROR",
                error=type(exc).__name__
            )

            engine["send"](
                chat,
                "DOOM | UNVERIFIED\n"
                "Screenshot processing failed."
            )

    engine["handle"] = handle

    log(
        "SCREENSHOT HANDLER READY",
        live=LIVE,
        trading=False
    )

    return engine


def main():

    self_test()

    with urllib.request.urlopen(
        BASE_URL,
        timeout=40
    ) as response:

        source = response.read().decode("utf-8")

    required = (
        "def load_guardian(",
        "def boot_unified(",
        "def unified_polling("
    )

    if not all(
        marker in source for marker in required
    ):

        raise RuntimeError(
            "Unified worker compatibility failure"
        )

    base = {
        "__name__": "doom_unified",
        "__file__": "/app/doom.py"
    }

    exec(
        compile(
            source,
            "doom_unified.py",
            "exec"
        ),
        base
    )

    original_loader = base["load_guardian"]

    def upgraded_loader():

        engine = original_loader()

        return install_screenshot_handler(engine)

    base["load_guardian"] = upgraded_loader

    base["VERSION_UNIFIED"] = VERSION

    base["__name__"] = "__main__"

    log(
        "STARTUP",
        live=LIVE,
        shadow=not LIVE,
        trading=False
    )

    base["boot_unified"]()


if __name__ == "__main__":

    main()
