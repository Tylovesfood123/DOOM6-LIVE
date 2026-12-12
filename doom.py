
import os
import time
import socket
import tempfile
import urllib.request
import urllib.error

from pathlib import Path
from PIL import Image

from doom_review import (
    review_report,
    self_test
)

from doom_review_ocr import read_review

VERSION = "DOOM NETWORK RECOVERY V1"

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

RETRY_DELAYS = (0, 1, 3)


def log(event, *details):

    print(
        VERSION,
        event,
        *details,
        flush=True
    )


def error_type(exc):

    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP_{exc.code}"

    if isinstance(exc, urllib.error.URLError):
        return (
            "NETWORK_"
            + type(exc.reason).__name__
        )

    return type(exc).__name__


def load_module(ref, name):

    source = None

    for delay in RETRY_DELAYS:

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

            break

        except (
            urllib.error.URLError,
            TimeoutError,
            OSError
        ) as exc:

            log(
                "MODULE DOWNLOAD ERROR",
                name,
                error_type(exc)
            )

    if source is None:

        raise RuntimeError(
            "Module download failed: " + name
        )

    namespace = {
        "__name__": name,
        "__file__": "/app/doom.py"
    }

    exec(
        compile(source, name + ".py", "exec"),
        namespace
    )

    return namespace


def download_with_retry(engine, file_id, path):

    for attempt, delay in enumerate(
        RETRY_DELAYS,
        start=1
    ):

        if delay:
            time.sleep(delay)

        try:

            path.unlink(missing_ok=True)

            log(
                "IMAGE DOWNLOAD START",
                attempt
            )

            engine["download_image"](
                file_id,
                path
            )

            if not path.exists():

                raise OSError(
                    "Image file missing"
                )

            if path.stat().st_size == 0:

                raise OSError(
                    "Empty image file"
                )

            with Image.open(path) as image:

                image.verify()

            log(
                "IMAGE DOWNLOAD SUCCESS",
                attempt,
                path.stat().st_size
            )

            return True

        except Exception as exc:

            log(
                "IMAGE DOWNLOAD ERROR",
                attempt,
                error_type(exc)
            )

            if isinstance(
                exc,
                urllib.error.HTTPError
            ):

                if exc.code in (
                    400, 401, 403, 404
                ):
                    break

    return False


def safe_send(engine, chat, message):

    try:

        engine["send"](
            chat,
            message
        )

    except Exception as exc:

        log(
            "TELEGRAM SEND ERROR",
            error_type(exc)
        )


def format_result(result):

    legs = result.get("legs", {})
    total = result.get("total")

    if not legs:

        return (
            "⚪ UNVERIFIED\n"
            "No complete picks recognized."
        )

    percentages = [
        (asset, row["percentage"])
        for asset, row in legs.items()
        if type(row.get("percentage"))
        in (int, float)
    ]

    lines = [
        "⚪ UNVERIFIED",
        f"Recognized: {len(legs)}/{total}"
    ]

    if percentages:

        asset, percentage = min(
            percentages,
            key=lambda item: item[1]
        )

        lines.append(
            f"Lowest displayed: "
            f"{asset} {percentage:g}%"
        )

    source = result.get(
        "source",
        "UNKNOWN"
    )

    if source == "GEMINI_VISION":

        lines.append(
            "Reader: AI Vision"
        )

    elif source == "OCR_FALLBACK":

        lines.append(
            "Reader: OCR backup"
        )

    lines.append(
        "Position and expiry not verified."
    )

    return "\n".join(lines)


def install_reader(engine):

    original = engine["handle"]

    def handle(message):

        chat = str(
            message.get(
                "chat", {}
            ).get("id", "")
        )

        if chat != str(engine["OWNER"]):
            return

        photos = message.get("photo", [])
        document = message.get("document", {})

        file_id = None

        if photos:

            file_id = photos[-1].get(
                "file_id"
            )

        elif document.get(
            "mime_type", ""
        ).startswith("image/"):

            file_id = document.get(
                "file_id"
            )

        if not file_id:

            return original(message)

        received = message.get("date")

        if not isinstance(
            received,
            (int, float)
        ):

            safe_send(
                engine,
                chat,
                "⚪ UNVERIFIED\n"
                "Message timestamp missing."
            )

            return

        age = time.time() - received

        if not -5 <= age <= 120:

            safe_send(
                engine,
                chat,
                "⚪ UNVERIFIED\n"
                "Screenshot message too old."
            )

            return

        log("SCREENSHOT RECEIVED")

        try:

            with tempfile.TemporaryDirectory() as folder:

                path = (
                    Path(folder)
                    / "screen.jpg"
                )

                downloaded = download_with_retry(
                    engine,
                    file_id,
                    path
                )

                if not downloaded:

                    safe_send(
                        engine,
                        chat,
                        "⚪ UNVERIFIED\n"
                        "Image download failed."
                    )

                    return

                log("VISION PROCESSING START")

                try:

                    result = read_review(path)

                except Exception as exc:

                    log(
                        "VISION PROCESSING ERROR",
                        error_type(exc)
                    )

                    safe_send(
                        engine,
                        chat,
                        "⚪ UNVERIFIED\n"
                        "Vision processing failed."
                    )

                    return

            if not result:

                log("NO VERIFIED IMAGE DATA")

                safe_send(
                    engine,
                    chat,
                    "⚪ UNVERIFIED\n"
                    "Screenshot details unreadable "
                    "or unsupported."
                )

                return

            log(
                "SCREENSHOT PROCESSED",
                result.get("source"),
                len(result.get("legs", {})),
                result.get("total")
            )

            safe_send(
                engine,
                chat,
                format_result(result)
            )

        except Exception as exc:

            log(
                "SCREENSHOT PIPELINE ERROR",
                error_type(exc)
            )

            safe_send(
                engine,
                chat,
                "⚪ UNVERIFIED\n"
                "Screenshot pipeline failed."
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

        log(
            "CORE READY",
            "live=", LIVE,
            "guardian=True",
            "trading=False"
        )

        return engine

    base["load_guardian"] = upgraded_loader

    base["__name__"] = "__main__"

    base["boot_unified"]()


if __name__ == "__main__":
    main()
