
import os
import json
import time
import re
import threading
import subprocess
import textwrap
import urllib.request

from pathlib import Path
from datetime import datetime, timezone

VERSION = "DOOM V9.1"

ROOT = Path(__file__).resolve().parent

REPO = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "4ec80e363da9f4f47281cd9ddc4f65632050516d"

SHADOW = os.getenv("DOOM_SHADOW_MODE", "1") != "0"

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT = os.getenv("TELEGRAM_CHAT_ID", "").strip()

if not SHADOW and (not TOKEN or not CHAT):
    raise RuntimeError("Missing Telegram configuration")

INTERVAL = max(
    60,
    int(os.getenv("SCAN_INTERVAL_SECONDS", "120"))
)

REPORT_INTERVAL = 3600

WORK = Path(
    os.getenv("DOOM_DATA_DIR", "/app/data")
).resolve()

if SHADOW:
    WORK = WORK / "v9-shadow"

WORK.mkdir(parents=True, exist_ok=True)
os.chdir(WORK)

DATA = WORK / ".doom6"
DATA.mkdir(exist_ok=True)

LOCK = threading.Lock()

PENDING = []

RUNTIME = {
    "scans": 0,
    "errors": 0,
    "running": False,
    "last_scan": "Pending",
    "duration": 0
}

COMMANDS = {
    "/predict", "/updown", "/btc",
    "/eth", "/sol", "/xrp", "/doge",
    "/gold", "/silver", "/oil",
    "/flip", "/best", "/scan",
    "/combo", "/early", "/fakeout",
    "/exit", "/gaps", "/performance"
}


def now():
    return datetime.now(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )


def load(path):
    try:
        result = json.loads(Path(path).read_text())
        return result if isinstance(result, dict) else {}
    except Exception:
        return {}


def save(path, value):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value))
    os.replace(tmp, path)


def telegram(method, payload):
    if SHADOW:
        raise RuntimeError(
            "Telegram network access disabled in shadow mode"
        )

    url = (
        "https://api.telegram.org/bot"
        + TOKEN + "/" + method
    )

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json"
        }
    )

    try:
        with urllib.request.urlopen(
            req, timeout=40
        ) as response:
            result = json.load(response)

        if not result.get("ok"):
            raise RuntimeError()

        return result["result"]

    except Exception:
        raise RuntimeError(
            "Telegram request failed"
        ) from None


def send(message):
    if SHADOW:
        print(
            "SHADOW REPORT:\n" + message,
            flush=True
        )
        return

    telegram("sendMessage", {
        "chat_id": CHAT,
        "text": message[:3900]
    })


def accuracy():
    ledger = load(
        DATA / "v7_forecast_log.json"
    )

    evaluated = [
        p for p in ledger.values()
        if isinstance(p, dict)
        and p.get("outcome") in ("UP", "DOWN")
    ]

    total = len(evaluated)

    wins = sum(
        p.get("correct") is True
        for p in evaluated
    )

    losses = total - wins

    rate = (
        f"{wins / total:.1%}"
        if total else "Collecting data"
    )

    assets = {}
    confidence = {}

    for p in evaluated:
        asset = p.get("asset", "UNKNOWN")

        group = assets.setdefault(
            asset, [0, 0]
        )

        group[0] += 1
        group[1] += int(
            p.get("correct") is True
        )

        score = p.get("confidence", 0)

        if not isinstance(score, (int, float)):
            continue

        if score >= 0.90:
            bucket = "90-100%"
        elif score >= 0.80:
            bucket = "80-89%"
        elif score >= 0.70:
            bucket = "70-79%"
        elif score >= 0.60:
            bucket = "60-69%"
        else:
            bucket = "Below 60%"

        group = confidence.setdefault(
            bucket, [0, 0]
        )

        group[0] += 1
        group[1] += int(
            p.get("correct") is True
        )

    lines = [
        VERSION + " | ACCURACY",
        now(),
        "",
        f"Evaluated: {total}",
        f"Correct: {wins}",
        f"Incorrect: {losses}",
        f"Directional accuracy: {rate}",
        "",
        "BY ASSET"
    ]

    for asset, values in sorted(
        assets.items(),
        key=lambda item: item[1][0],
        reverse=True
    )[:20]:
        count, correct = values

        lines.append(
            f"{asset}: {correct}/{count} "
            f"({correct/count:.0%})"
        )

    lines.extend([
        "",
        "BY MODEL CONFIDENCE"
    ])

    for bucket, values in sorted(
        confidence.items()
    ):
        count, correct = values

        lines.append(
            f"{bucket}: {correct}/{count} "
            f"({correct/count:.0%})"
        )

    lines.extend([
        "",
        f"Shadow mode: {SHADOW}",
        "Available rolling history.",
        "Flat and unresolved forecasts excluded.",
        "Overlapping forecasts may be correlated.",
        "Model confidence is not calibrated.",
        "Not evidence of profitability.",
        "No automated trades."
    ])

    return "\n".join(lines)


def status():
    with LOCK:
        r = dict(RUNTIME)

    return (
        VERSION + " | SYSTEM STATUS\n"
        + now()
        + "\n\nWorker: ONLINE"
        + f"\nSuccessful scans: {r['scans']}"
        + f"\nErrors: {r['errors']}"
        + f"\nScanning: {r['running']}"
        + f"\nScan interval: {INTERVAL}s"
        + f"\nLast scan: {r['last_scan']}"
        + f"\nScan duration: {r['duration']}s"
        + f"\nShadow mode: {SHADOW}"
        + "\nHourly reports enabled."
        + "\nNo automated trades."
    )


def help_menu():
    return (
        VERSION + " | COMMAND CENTER\n\n"
        "/status - System status\n"
        "/accuracy - Forecast evaluation\n"
        "/predict - Directional forecasts\n"
        "/updown - Directional rankings\n"
        "/btc - Bitcoin\n"
        "/eth - Ethereum\n"
        "/sol - Solana\n"
        "/xrp - XRP\n"
        "/doge - Dogecoin\n"
        "/gold - Gold\n"
        "/silver - Silver\n"
        "/oil - WTI\n"
        "/flip - Direction changes\n"
        "/best - Entry watches\n"
        "/scan - Market watches\n"
        "/combo - Two-market watches\n"
        "/early - Early patterns\n"
        "/fakeout - Failed breakouts\n"
        "/exit - Exit watches\n"
        "/gaps - Coverage gaps\n"
        "/performance - Entry results\n\n"
        "Experimental forecasts.\n"
        "No automated trades."
    )


def handle(text):
    if not text.strip():
        return

    command = (
        text.strip().lower()
        .split()[0].split("@")[0]
    )

    if command in ("/start", "/help"):
        send(help_menu())
        return

    if command == "/status":
        send(status())
        return

    if command == "/accuracy":
        send(accuracy())
        return

    if command not in COMMANDS:
        send("Unknown command. Send /help.")
        return

    with LOCK:
        if command in PENDING:
            accepted = True
        elif len(PENDING) < 20:
            PENDING.append(command)
            accepted = True
        else:
            accepted = False

    if accepted:
        send(
            VERSION + " | REQUEST RECEIVED\n"
            + command
            + "\nProcessing in the next scan."
        )
    else:
        send("Queue full. Try again later.")


def telegram_worker():
    path = DATA / "telegram.json"

    offset = load(path).get("offset", 0)

    while True:
        try:
            updates = telegram("getUpdates", {
                "offset": offset,
                "timeout": 25,
                "limit": 20,
                "allowed_updates": ["message"]
            })

            for update in updates:
                message = update.get("message", {})

                chat_id = str(
                    message.get("chat", {}).get("id")
                )

                age = time.time() - message.get(
                    "date", 0
                )

                if chat_id == CHAT and 0 <= age <= 900:
                    handle(message.get("text", ""))

                offset = update["update_id"] + 1

                save(path, {"offset": offset})

        except Exception:
            print(
                "Telegram polling retry",
                flush=True
            )
            time.sleep(5)


def report_worker():
    path = DATA / "v9_report.json"

    last = load(path).get(
        "last", time.time()
    )

    while True:
        if time.time() - last >= REPORT_INTERVAL:
            try:
                send(accuracy())
                last = time.time()
                save(path, {"last": last})

            except Exception:
                print(
                    "Report delivery retry",
                    flush=True
                )

        time.sleep(15)


def fetch_original():
    url = (
        REPO + PIN
        + "/.github/workflows/blank.yml"
    )

    for attempt in range(5):
        try:
            with urllib.request.urlopen(
                url, timeout=30
            ) as response:
                return response.read().decode()

        except Exception:
            print(
                "Scanner download retry",
                attempt + 1,
                flush=True
            )
            time.sleep(10)

    raise RuntimeError(
        "Unable to retrieve pinned scanner"
    )


def shell_block(source):
    return textwrap.dedent(
        source.split(
            "        run: |\n", 1
        )[1].split(
            "\n      - name: Save intelligence history",
            1
        )[0]
    )


def prepare():
    wrapper = (
        ROOT / ".github/workflows/blank.yml"
    ).read_text()

    if "MAX_AUTO_ALERTS" not in wrapper:
        raise RuntimeError(
            "Expected V7 intelligence wrapper"
        )

    original = fetch_original()

    if SHADOW:
        pattern = (
            r"(?m)^([ \t]*)"
            r"def send\(([^\n]*)\):[ \t]*$"
        )

        def mute(match):
            indent = match.group(1)

            return (
                match.group(0)
                + "\n"
                + indent
                + "    return"
            )

        original, count = re.subn(
            pattern,
            mute,
            original,
            count=1
        )

        if count != 1:
            raise RuntimeError(
                "Shadow safety guard missing"
            )

    source_dir = WORK / ".github/workflows"

    source_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    (source_dir / "blank.yml").write_text(
        original
    )

    script = shell_block(wrapper)

    start_marker = (
        'state = Path(".doom6/telegram.json")'
    )

    end_marker = "source = Path("

    if start_marker not in script:
        raise RuntimeError(
            "Legacy polling boundary missing"
        )

    start = script.index(start_marker)

    end = script.index(
        end_marker, start
    )

    replacement = (
        'commands = json.loads('
        'os.environ.get("V9_REQUESTS", "[]"))\n'
        'offset = 0\n\n'
    )

    script = (
        script[:start]
        + replacement
        + script[end:]
    )

    offset_copy = (
        "cp /tmp/doom6-offset.json "
        ".doom6/telegram.json"
    )

    if offset_copy not in script:
        raise RuntimeError(
            "Legacy offset boundary missing"
        )

    script = script.replace(
        offset_copy, ":"
    )

    if 'telegram("getUpdates"' in script:
        raise RuntimeError(
            "Duplicate Telegram poller detected"
        )

    if SHADOW:
        script = script.replace(
            'def send(message):',
            'def send(message):\n    return',
            1
        )

    # Check shell syntax before running.
    subprocess.run(
        ["bash", "-n"],
        input=script,
        text=True,
        check=True
    )

    # Check the wrapper's embedded Python.
    wrapper_python = script.split(
        "python3 - <<'PY'\n", 1
    )[1].split("\nPY\n", 1)[0]

    compile(
        wrapper_python,
        "doom_v9_wrapper",
        "exec"
    )

    print(
        "Wrapper syntax checks passed",
        flush=True
    )

    return script


SCRIPT = prepare()

threading.Thread(
    target=report_worker,
    daemon=True
).start()

if not SHADOW:
    threading.Thread(
        target=telegram_worker,
        daemon=True
    ).start()

    try:
        send(
            VERSION + " | ONLINE\n\n"
            "Independent command listener active.\n"
            f"Scan interval: {INTERVAL}s\n"
            "Hourly accuracy reports enabled.\n"
            "No automated trades."
        )
    except Exception:
        print(
            "Startup notification failed",
            flush=True
        )

print(
    VERSION,
    "started",
    "shadow:", SHADOW,
    "interval:", INTERVAL,
    flush=True
)

while True:
    started = time.monotonic()

    with LOCK:
        RUNTIME["running"] = True

        batch = PENDING[:5]
        del PENDING[:5]

    env = dict(os.environ)

    env["BOT_TOKEN"] = TOKEN
    env["CHAT_ID"] = CHAT

    env["DATA_KEY"] = os.getenv(
        "TWELVE_DATA_API_KEY", ""
    )

    env["EVENT"] = "schedule"

    env["V9_REQUESTS"] = json.dumps(batch)

    if SHADOW:
        # Defense in depth: remove live Telegram
        # credentials from the scanner subprocess.
        env.pop("TELEGRAM_BOT_TOKEN", None)
        env.pop("TELEGRAM_CHAT_ID", None)

        env["BOT_TOKEN"] = "shadow-disabled"
        env["CHAT_ID"] = "shadow-disabled"

    success = False

    try:
        result = subprocess.run(
            ["bash", "-e", "-c", SCRIPT],
            env=env,
            timeout=480
        )

        success = result.returncode == 0

        print(
            VERSION,
            "scan exit:",
            result.returncode,
            flush=True
        )

    except subprocess.TimeoutExpired:
        print(
            "Scan timed out",
            flush=True
        )

    except Exception:
        print(
            "Scan execution failed",
            flush=True
        )

    with LOCK:
        RUNTIME["running"] = False
        RUNTIME["last_scan"] = now()

        RUNTIME["duration"] = round(
            time.monotonic() - started, 1
        )

        if success:
            RUNTIME["scans"] += 1
        else:
            RUNTIME["errors"] += 1

    if not success and batch:
        try:
            send(
                VERSION + " | SCAN FAILED\n"
                "Please retry: "
                + ", ".join(batch)
            )
        except Exception:
            pass

    elapsed = time.monotonic() - started

    time.sleep(
        max(5, INTERVAL - elapsed)
    )
