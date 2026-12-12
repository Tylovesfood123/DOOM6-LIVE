
# DOOM V12.2 UNIFIED
# Original scanner + Screenshot Intelligence + Guardian
# Shadow first. No automated trading.

import os
import json
import time
import queue
import threading
import urllib.request
import urllib.error
from pathlib import Path

VERSION_UNIFIED = "DOOM V12.2"

REPO_UNIFIED = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

SCANNER_PIN = "bc6e614a4a7106b0fdbdb527b87d418aa5d28e4e"
GUARDIAN_PIN = "475eeed9921c4caf1c20b1f5987a6765f6a28cb7"

TEST_MODE = not (
    os.getenv("DOOM_SHADOW_MODE") == "0"
    and os.getenv("DOOM_UNIFIED_LIVE") == "1"
)

os.environ["DOOM_SHADOW_MODE"] = (
    "1" if TEST_MODE else "0"
)

BOT = os.getenv(
    "TELEGRAM_BOT_TOKEN", ""
).strip().strip("\"'").strip()

OWNER_ID = os.getenv(
    "TELEGRAM_CHAT_ID", ""
).strip().strip("\"'").strip()

REAL_COMPILE = compile
JOBS = queue.Queue(maxsize=30)
ENGINE = None
INSTALLED = False

NEW_COMMANDS = {
    "/analyze", "/watch", "/positions",
    "/stopwatch", "/clear"
}


def ulog(event, **data):
    print(
        VERSION_UNIFIED,
        event,
        json.dumps(data, default=str),
        flush=True
    )


def fetch_source(pin):
    delay = 5

    while True:
        try:
            url = REPO_UNIFIED + pin + "/doom.py"

            with urllib.request.urlopen(
                url, timeout=40
            ) as response:
                return response.read().decode("utf-8")

        except Exception as exc:
            ulog(
                "SOURCE RETRY",
                error=type(exc).__name__
            )

            time.sleep(delay)
            delay = min(120, delay * 2)


class ConnectionErrorSafe(Exception):

    def __init__(self, code=0, retry=5):
        self.code = code
        self.retry = retry
        super().__init__(
            f"Telegram error {code}"
        )


def unified_telegram(method, payload=None):

    if TEST_MODE:
        raise ConnectionErrorSafe()

    if method not in {
        "getMe", "getUpdates",
        "getFile", "sendMessage"
    }:
        raise ValueError("Method blocked")

    url = (
        "https://api.telegram.org/bot"
        + BOT + "/" + method
    )

    request = urllib.request.Request(
        url,
        data=(
            None if method == "getMe"
            else json.dumps(
                payload or {}
            ).encode()
        ),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "DOOM-V12.2"
        },
        method=(
            "GET" if method == "getMe"
            else "POST"
        )
    )

    try:
        with urllib.request.urlopen(
            request, timeout=40
        ) as response:
            result = json.load(response)

        if not result.get("ok"):
            raise ConnectionErrorSafe(
                result.get("error_code", 0),
                (result.get("parameters") or {})
                .get("retry_after", 5)
            )

        return result.get("result")

    except urllib.error.HTTPError as exc:

        retry = 5

        try:
            body = json.loads(exc.read(65536))
            retry = int(
                (body.get("parameters") or {})
                .get("retry_after", 5)
            )
        except Exception:
            pass

        ulog(
            "TELEGRAM HTTP ERROR",
            method=method,
            code=exc.code
        )

        raise ConnectionErrorSafe(
            exc.code, retry
        ) from None

    except ConnectionErrorSafe:
        raise

    except Exception as exc:

        ulog(
            "TELEGRAM CONNECTION ERROR",
            error=type(exc).__name__
        )

        raise ConnectionErrorSafe() from None


def unified_send(chat, message):

    if TEST_MODE:
        ulog("SHADOW RESPONSE", message=message)
        return

    if str(chat) != OWNER_ID:
        return

    message = str(message)

    for start in range(0, len(message), 3500):
        unified_telegram(
            "sendMessage",
            {
                "chat_id": OWNER_ID,
                "text": message[start:start + 3500]
            }
        )


def notice(message):
    try:
        unified_send(OWNER_ID, message)
    except Exception:
        ulog("DELIVERY FAILED")


def load_guardian():

    source = fetch_source(GUARDIAN_PIN)

    engine = {
        "__name__": "unified_guardian",
        "__file__": "/app/doom.py"
    }

    exec(
        REAL_COMPILE(
            source,
            "unified_guardian.py",
            "exec"
        ),
        engine
    )

    required = {
        "handle",
        "guardian_worker",
        "read_screenshot",
        "analyze_session",
        "WATCH",
        "SESSIONS"
    }

    if not required.issubset(engine):
        raise RuntimeError(
            "Guardian compatibility failure"
        )

    engine["TOKEN"] = BOT
    engine["OWNER"] = (
        "shadow-local" if TEST_MODE else OWNER_ID
    )

    engine["VERSION"] = VERSION_UNIFIED
    engine["telegram"] = unified_telegram
    engine["send"] = unified_send

    folder = Path(
        "/app/data/v122-shadow"
        if TEST_MODE
        else "/app/data/v122-live"
    )

    folder.mkdir(parents=True, exist_ok=True)

    engine["STATE_DIR"] = folder
    engine["STATE_FILE"] = folder / "guardian.json"

    engine["WATCH"].clear()
    engine["SESSIONS"].clear()

    if "load_state" in engine:
        engine["load_state"]()

    # Restore scanner mode after loading V12.
    os.environ["DOOM_SHADOW_MODE"] = (
        "1" if TEST_MODE else "0"
    )

    ulog("GUARDIAN LOADED", polling=False)

    return engine


def menu():

    return (
        "DOOM V12.2 | UNIFIED COMMAND CENTER\n\n"
        "ORIGINAL SCANNER\n"
        "/status /accuracy /predict /updown\n"
        "/btc /eth /sol /xrp /doge\n"
        "/gold /silver /oil\n"
        "/flip /best /scan /combo\n"
        "/early /fakeout /exit\n"
        "/gaps /performance\n\n"
        "SCREENSHOT INTELLIGENCE\n"
        "Send one or more market screenshots.\n"
        "/analyze - Analyze screenshots\n"
        "/combo 2 - Two-leg analysis\n"
        "/combo 5 - Five-leg analysis\n"
        "/combo 17 - Seventeen-leg analysis\n"
        "/combo 21 - Twenty-one-leg analysis\n"
        "/clear - Clear screenshots\n\n"
        "GUARDIAN\n"
        "/watch TICKER - Monitor combo\n"
        "/positions - Watched combo\n"
        "/guardian - Guardian status\n"
        "/stopwatch - Stop monitoring\n\n"
        "Experimental paper analysis.\n"
        "No automated trades."
    )


def route(message):

    if TEST_MODE:
        return

    chat = str(
        message.get("chat", {}).get("id", "")
    )

    if chat != OWNER_ID:
        return

    photos = message.get("photo") or []

    document = message.get("document") or {}

    if photos or document.get(
        "mime_type", ""
    ).startswith("image/"):

        enqueue(message)
        return

    text = message.get("text", "").strip()

    if not text:
        return

    parts = text.split()
    command = parts[0].split("@")[0].lower()

    if not command.startswith("/"):
        command = "/" + command

    if command in {"/start", "/help", "/doom"}:
        notice(menu())
        return

    if command == "/guardian":

        notice(
            "DOOM V12.2 GUARDIAN\n"
            f"Watched combos: {len(ENGINE['WATCH'])}\n"
            f"Sessions: {len(ENGINE['SESSIONS'])}\n"
            f"Queue: {JOBS.qsize()}\n"
            "Cash-out pricing: Unverified\n"
            "No automated trades."
        )

        return

    if command in NEW_COMMANDS or (
        command == "/combo" and len(parts) > 1
    ):

        message = dict(message)
        message["text"] = " ".join(
            [command] + parts[1:]
        )

        enqueue(message)
        return

    # Preserve original V10.3 commands.
    handle(text)


def enqueue(message):

    try:
        JOBS.put_nowait(message)

    except queue.Full:
        notice("Analysis queue full. Retry shortly.")


def analysis_worker():

    while True:

        message = JOBS.get()

        try:
            ENGINE["handle"](message)

        except Exception as exc:

            ulog(
                "ANALYSIS ERROR",
                error=type(exc).__name__
            )

            notice(
                "Analysis incomplete. "
                "Please retry with fresh screenshots."
            )

        finally:
            JOBS.task_done()


def guardian_supervisor():

    while True:

        try:
            ENGINE["guardian_worker"]()

        except Exception as exc:
            ulog(
                "GUARDIAN RETRY",
                error=type(exc).__name__
            )

        time.sleep(10)


def unified_polling():

    if TEST_MODE:
        ulog("SHADOW POLLING DISABLED")
        return

    path = DATA / "telegram.json"
    offset = load(path).get("offset", 0)

    delay = 5
    authenticated = False

    while True:

        try:

            if not authenticated:

                bot = unified_telegram("getMe")

                if not bot or not bot.get("is_bot"):
                    raise ConnectionErrorSafe()

                authenticated = True

                ulog(
                    "TELEGRAM ONLINE",
                    username=bot.get("username")
                )

            updates = unified_telegram(
                "getUpdates",
                {
                    "offset": offset,
                    "timeout": 25,
                    "limit": 20,
                    "allowed_updates": ["message"]
                }
            )

            delay = 5

            for update in updates or []:

                message = update.get("message", {})

                age = time.time() - message.get(
                    "date", 0
                )

                if 0 <= age <= 900:

                    try:
                        route(message)

                    except Exception as exc:
                        ulog(
                            "ROUTING ERROR",
                            error=type(exc).__name__
                        )

                offset = max(
                    offset,
                    update["update_id"] + 1
                )

                save(path, {"offset": offset})

        except Exception as exc:

            authenticated = False

            code = getattr(exc, "code", 0)

            wait = max(
                delay,
                getattr(exc, "retry", 5)
            )

            if code in (401, 403, 404):
                wait = max(wait, 60)

            if code == 409:
                wait = max(wait, 30)

            if code == 429:
                wait += 1

            ulog(
                "TELEGRAM RECONNECT",
                code=code,
                retry_seconds=wait
            )

            time.sleep(wait)
            delay = min(300, delay * 2)


def shadow_test():

    folder = Path(
        os.getenv(
            "DOOM_SHADOW_SCREENSHOT_DIR",
            "/app/test-screenshots"
        )
    )

    if not folder.is_dir():

        ulog(
            "SHADOW TEST WAITING",
            reason="No local screenshots"
        )

        return

    session = {
        "time": time.time(),
        "targets": set(),
        "assets": set(),
        "images": 0
    }

    images = sorted(
        p for p in folder.iterdir()
        if p.is_file()
        and p.suffix.lower() in {
            ".jpg", ".jpeg", ".png", ".webp"
        }
    )[:12]

    for image in images:

        try:

            if image.stat().st_size > 10000000:
                continue

            result = ENGINE["read_screenshot"](image)

            session["targets"].update(
                result["targets"]
            )

            session["assets"].update(
                result["assets"]
            )

            session["images"] += 1

            ulog(
                "SHADOW OCR",
                assets=sorted(result["assets"]),
                targets=len(result["targets"])
            )

        except Exception as exc:

            ulog(
                "OCR ERROR",
                error=type(exc).__name__
            )

    session["time"] = time.time()

    ENGINE["SESSIONS"]["shadow-local"] = session

    try:

        size = int(
            os.getenv(
                "DOOM_SHADOW_COMBO_SIZE", "2"
            )
        )

        ENGINE["analyze_session"](
            "shadow-local",
            max(2, min(21, size))
        )

    except Exception as exc:

        ulog(
            "SHADOW ANALYSIS ERROR",
            error=type(exc).__name__
        )


def install_unified():

    global ENGINE
    global INSTALLED

    if INSTALLED:
        return

    ENGINE = load_guardian()

    globals()["telegram"] = unified_telegram
    globals()["telegram_worker"] = unified_polling

    threading.Thread(
        target=analysis_worker,
        daemon=True
    ).start()

    threading.Thread(
        target=guardian_supervisor,
        daemon=True
    ).start()

    INSTALLED = True

    ulog(
        "UNIFIED READY",
        shadow=TEST_MODE,
        original_scanner=True,
        screenshot_intelligence=True,
        guardian=True,
        telegram_pollers=0 if TEST_MODE else 1,
        trading=False
    )

    if TEST_MODE:

        threading.Thread(
            target=shadow_test,
            daemon=True
        ).start()


def compile_hook(
    source, filename, mode, *args, **kwargs
):

    if isinstance(source, str):

        marker = "SCRIPT = prepare()"

        if (
            "def telegram_worker():" in source
            and "def report_worker():" in source
            and "def prepare():" in source
        ):

            if source.count(marker) != 1:
                raise RuntimeError(
                    "Scanner hook mismatch"
                )

            source = source.replace(
                marker,
                "install_unified()\n\n" + marker,
                1
            )

            ulog("SCANNER HOOK INSTALLED")

    return REAL_COMPILE(
        source, filename, mode,
        *args, **kwargs
    )


def boot_unified():

    ulog(
        "STARTUP",
        shadow=TEST_MODE,
        trading=False,
        max_legs=21
    )

    if not TEST_MODE and (
        not BOT or not OWNER_ID
    ):
        raise RuntimeError(
            "Missing Telegram configuration"
        )

    source = fetch_source(SCANNER_PIN)

    globals()["compile"] = compile_hook

    exec(
        REAL_COMPILE(
            source,
            "/app/doom.py",
            "exec"
        ),
        globals()
    )


if __name__ == "__main__":
    boot_unified()
