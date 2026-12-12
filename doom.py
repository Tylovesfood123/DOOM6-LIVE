import os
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


def load_module(ref, name):

    with urllib.request.urlopen(
        ROOT + ref + "/doom.py",
        timeout=40
    ) as response:

        source = response.read().decode("utf-8")

    namespace = {
        "__name__": name,
        "__file__": "/app/doom.py"
    }

    exec(
        compile(source, name + ".py", "exec"),
        namespace
    )

    return namespace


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

        file_id = None

        if photos:
            file_id = photos[-1]["file_id"]

        elif document.get(
            "mime_type", ""
        ).startswith("image/"):

            file_id = document.get("file_id")

        if not file_id:
            return original(message)

        received = message.get("date", 0)

        if not -5 <= time.time() - received <= 30:

            engine["send"](
                chat,
                "UNVERIFIED | Stale message"
            )

            return

        try:

            with tempfile.TemporaryDirectory() as folder:

                path = Path(folder) / "screen.jpg"

                engine["download_image"](
                    file_id,
                    path
                )

                result = read_review(path)

            if result:

                session = merge_review(
                    chat,
                    result
                )

                engine["send"](
                    chat,
                    review_report(session)
                )

                return

            engine["send"](
                chat,
                "UNVERIFIED | Contract identity, "
                "direction or ownership not confirmed."
            )

        except Exception as exc:

            print(
                "DOOM SCREENSHOT ERROR",
                type(exc).__name__,
                flush=True
            )

            engine["send"](
                chat,
                "UNVERIFIED | Image processing failed"
            )

    engine["handle"] = handle

    return engine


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

        print(
            "DOOM CORE READY",
            "live=", LIVE,
            "guardian=True",
            "trading=False",
            flush=True
        )

        return engine

    base["load_guardian"] = upgraded_loader

    base["__name__"] = "__main__"

    base["boot_unified"]()


if __name__ == "__main__":
    main()
