
import os
import time
import tempfile
import urllib.request

from pathlib import Path
from PIL import Image

from doom_review_ocr import (
    read_review,
    format_beta
)

VERSION = "DOOM BETA FINAL READER"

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


def log(*args):

    print(VERSION, *args, flush=True)


def load_module(ref, name):

    for delay in (0, 1, 3):

        if delay:
            time.sleep(delay)

        try:

            with urllib.request.urlopen(
                ROOT + ref + "/doom.py",
                timeout=40
            ) as response:

                source = response.read().decode(
                    "utf-8"
                )

            namespace = {
                "__name__": name,
                "__file__": "/app/doom.py"
            }

            exec(
                compile(
                    source,
                    name + ".py",
                    "exec"
                ),
                namespace
            )

            return namespace

        except Exception as exc:

            log(
                "MODULE ERROR",
                name,
                type(exc).__name__
            )

    raise RuntimeError(
        "Unable to load " + name
    )


def download_image(engine, file_id, path):

    for delay in (0, 1, 3):

        if delay:
            time.sleep(delay)

        try:

            path.unlink(missing_ok=True)

            engine["download_image"](
                file_id,
                path
            )

            with Image.open(path) as image:
                image.verify()

            log("IMAGE READY")

            return True

        except Exception as exc:

            log(
                "DOWNLOAD ERROR",
                type(exc).__name__
            )

    return False


def send(engine, chat, text):

    try:

        engine["send"](chat, text)

    except Exception as exc:

        log(
            "SEND ERROR",
            type(exc).__name__
        )


def install_reader(engine):

    original = engine["handle"]

    def handle(message):

        chat = str(
            message.get("chat", {}).get("id", "")
        )

        if chat != str(engine["OWNER"]):
            return

        photos = message.get("photo", [])
        document = message.get("document") or {}

        file_id = None

        if photos:

            file_id = photos[-1].get("file_id")

        elif document.get(
            "mime_type", ""
        ).startswith("image/"):

            file_id = document.get("file_id")

        if not file_id:

            return original(message)

        stamp = message.get("date")

        if (
            not isinstance(stamp, (int, float))
            or not -5 <= time.time() - stamp <= 120
        ):

            send(
                engine,
                chat,
                "⚪ UNVERIFIED\n"
                "Screenshot message expired."
            )

            return

        started = time.monotonic()

        log("SCREENSHOT RECEIVED")

        try:

            with tempfile.TemporaryDirectory() as folder:

                path = Path(folder) / "screen.jpg"

                if not download_image(
                    engine,
                    file_id,
                    path
                ):

                    send(
                        engine,
                        chat,
                        "⚪ UNVERIFIED\n"
                        "Image download failed."
                    )

                    return

                result = read_review(path)

            reply = format_beta(result)

            log(
                "ANALYSIS COMPLETE",
                round(
                    time.monotonic() - started,
                    2
                ),
                "SECONDS"
            )

            send(
                engine,
                chat,
                reply
            )

        except Exception as exc:

            log(
                "ANALYSIS ERROR",
                type(exc).__name__
            )

            send(
                engine,
                chat,
                "⚪ UNVERIFIED\n"
                "Screenshot analysis failed."
            )

    engine["handle"] = handle

    return engine


def main():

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

        log(
            "CORE READY",
            "LIVE", LIVE,
            "GUARDIAN", True,
            "TRADING", False
        )

        return engine

    base["load_guardian"] = upgraded_loader

    base["__name__"] = "__main__"

    base["boot_unified"]()


if __name__ == "__main__":
    main()
