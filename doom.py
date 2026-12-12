# ==========================================================
# DOOM TELEGRAM BETA
# Review screenshots + existing automatic Guardian
# Shadow validation before production activation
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
    self_test as review_test
)

from doom_review_ocr import read_review

VERSION = "DOOM TELEGRAM BETA"

BASE_COMMIT = (
    "79fcedd570a1970bf614edf37482ea9ac55d5ac6"
)

BASE_URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    + BASE_COMMIT + "/doom.py"
)

os.environ["DOOM_SHADOW_MODE"] = "1"
os.environ["DOOM_V13_LIVE"] = "0"
os.environ["DOOM_UNIFIED_LIVE"] = "0"


def log(event, **data):

    print(
        VERSION,
        event,
        json.dumps(data, default=str),
        flush=True
    )


# ==========================================================
# CONNECT REVIEW READER
# ==========================================================

def install_beta(engine):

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
                "UNVERIFIED | Missing timestamp"
            )

            return

        if not -5 <= time.time() - received <= 30:

            engine["send"](
                chat,
                "UNVERIFIED | Stale message"
            )

            return

        try:

            with tempfile.TemporaryDirectory() as folder:

                path = Path(folder) / "review.jpg"

                engine["download_image"](
                    file_id,
                    path
                )

                result = read_review(path)

            if result is None:

                # Existing Guardian handles
                # other screenshot layouts.

                return original(message)

            session = merge_review(
                chat,
                result
            )

            engine["send"](
                chat,
                review_report(session)
            )

            log(
                "REVIEW PROCESSED",
                recognized=len(session["legs"]),
                total=session["total"],
                owned_position=False,
                trading=False
            )

        except Exception as exc:

            log(
                "REVIEW ERROR",
                error=type(exc).__name__
            )

            engine["send"](
                chat,
                "UNVERIFIED | Screenshot processing failed"
            )

    engine["handle"] = handle

    log(
        "TELEGRAM BETA HANDLER INSTALLED",
        review_screenshots=True,
        overlapping_screenshots=True,
        guardian=True,
        shadow=True,
        trading=False
    )

    return engine


# ==========================================================
# OPTIONAL REAL IMAGE FIXTURES
# ==========================================================

def fixture_test():

    directory = Path("/app/test-screenshots")

    if not directory.exists():

        log("IMAGE FIXTURES MISSING")
        return

    for path in sorted(directory.iterdir())[:12]:

        if path.suffix.lower() not in (
            ".png", ".jpg", ".jpeg", ".webp"
        ):
            continue

        try:

            result = read_review(path)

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
                total=result["total"]
            )

        except Exception as exc:

            log(
                "FIXTURE ERROR",
                file=path.name,
                error=type(exc).__name__
            )


# ==========================================================
# START EXISTING GUARDIAN
# ==========================================================

def main():

    review_test()
    fixture_test()

    with urllib.request.urlopen(
        BASE_URL,
        timeout=40
    ) as response:

        source = response.read().decode("utf-8")

    if "def install_auto_reader(" not in source:

        raise RuntimeError(
            "Unexpected Guardian source"
        )

    base = {
        "__name__": "doom_auto_guardian",
        "__file__": "/app/doom.py"
    }

    exec(
        compile(
            source,
            "doom_auto_guardian.py",
            "exec"
        ),
        base
    )

    original_install = base["install_auto_reader"]

    def upgraded_install(
        engine,
        guardian,
        reader
    ):

        engine = original_install(
            engine,
            guardian,
            reader
        )

        return install_beta(engine)

    base["install_auto_reader"] = upgraded_install

    log(
        "BETA STARTUP",
        pinned_base=BASE_COMMIT,
        shadow=True,
        trading=False
    )

    base["main"]()


if __name__ == "__main__":

    main()
