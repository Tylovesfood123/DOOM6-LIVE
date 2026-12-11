
import os
import json
import time
import threading
import subprocess
import textwrap
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

VERSION = "DOOM V9"
ROOT = Path(__file__).resolve().parent

REPO = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "4ec80e363da9f4f47281cd9ddc4f65632050516d"

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
CHAT = os.environ["TELEGRAM_CHAT_ID"].strip()

os.environ["BOT_TOKEN"] = TOKEN
os.environ["CHAT_ID"] = CHAT
os.environ["DATA_KEY"] = os.environ.get(
    "TWELVE_DATA_API_KEY", ""
)
os.environ["EVENT"] = "schedule"

INTERVAL = max(
    60,
    int(os.environ.get("SCAN_INTERVAL_SECONDS", "60"))
)

REPORT_INTERVAL = 3600

SHADOW = os.environ.get(
    "DOOM_SHADOW_MODE", "1"
) == "1"

WORK = Path(
    os.environ.get("DOOM_DATA_DIR", "/app/data")
)

WORK.mkdir(parents=True, exist_ok=True)
os.chdir(WORK)

DATA = WORK / ".doom6"
DATA.mkdir(exist_ok=True)

BASE = "https://api.telegram.org/bot" + TOKEN

lock = threading.Lock()
pending = []

runtime = {
    "scans": 0,
    "errors": 0,
    "last_scan": None,
    "last_duration": 0,
    "running": False
}


def now():
    return datetime.now(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return {} if default is None else default


def save(path, value):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value))
    os.replace(tmp, path)


def telegram(method, payload):
    request = urllib.request.Request(
        BASE + "/" + method,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}
    )

    try:
        with urllib.request.urlopen(
            request, timeout=40
        ) as response:
            result = json.load(response)

        if not result.get("ok"):
            raise RuntimeError("Telegram rejected request")

        return result["result"]

    except Exception:
        raise RuntimeError(
            "Telegram request failed"
        ) from None


def send(message):
    if SHADOW:
        print(
            "SHADOW ALERT:",
            message[:3900],
            flush=True
        )
        return

    telegram("sendMessage", {
        "chat_id": CHAT,
        "text": message[:3900]
    })


def accuracy():
    ledger = load(DATA / "v7_forecast_log.json")

    if not isinstance(ledger, dict):
        ledger = {}

    evaluated = [
        p for p in ledger.values()
        if p.get("outcome") in ("UP", "DOWN")
    ]

    total = len(evaluated)

    wins = sum(
        1 for p in evaluated
        if p.get("correct")
    )

    losses = total - wins

    rate = (
        f"{wins / total:.1%}"
        if total else "Insufficient data"
    )

    groups = {}

    for p in evaluated:
        asset = p.get("asset", "UNKNOWN")

        group = groups.setdefault(
            asset, [0, 0]
        )

        group[0] += 1
        group[1] += int(bool(p.get("correct")))

    breakdown = []

    for asset, (count, correct) in sorted(
        groups.items(),
        key=lambda item: item[1][0],
        reverse=True
    ):
        breakdown.append(
            f"{asset}: {correct}/{count} "
            f"({correct/count:.0%})"
        )

    return (
        VERSION + " | ACCURACY REPORT\n"
        + now()
        + f"\n\nEvaluated: {total}"
        + f"\nCorrect: {wins}"
        + f"\nIncorrect: {losses}"
        + f"\nAccuracy: {rate}"
        + "\n\nBY ASSET\n"
        + "\n".join(breakdown[:20])
        + "\n\nRolling available history."
        + "\nOverlapping forecasts may be correlated."
        + "\nUnresolved and flat outcomes excluded."
        + "\nNot evidence of profitability."
    )


def status():
    with lock:
        snapshot = dict(runtime)

    return (
        VERSION + " | SYSTEM STATUS\n"
        + now()
        + "\n\nWorker: ONLINE"
        + f"\nCompleted scans: {snapshot['scans']}"
        + f"\nErrors: {snapshot['errors']}"
        + f"\nScan interval: {INTERVAL}s"
        + f"\nScanning: {snapshot['running']}"
        + f"\nLast scan: {snapshot['last_scan']}"
        + f"\nDuration: {snapshot['last_duration']}s"
        + f"\nShadow mode: {SHADOW}"
        + "\nNo automated trades."
    )


def help_menu():
    return (
        VERSION + " | COMMAND CENTER\n\n"
        "/status - Instant system status\n"
        "/accuracy - Instant accuracy report\n"
        "/predict - Directional forecasts\n"
        "/updown - Directional rankings\n"
        "/btc - Bitcoin\n"
        "/eth - Ethereum\n"
        "/sol - Solana\n"
        "/xrp - XRP\n"
        "/doge - Dogecoin\n"
        "/gold - Gold\n"
        "/silver - Silver\n"
        "/oil - Oil\n"
        "/flip - Reversals\n"
        "/best - Entry watches\n"
        "/combo - Two-market watches\n"
        "/early - Early patterns\n"
        "/fakeout - Failed breakouts\n"
        "/exit - Exit watches\n"
        "/performance - Entry-watch results\n"
        "/gaps - Coverage gaps\n"
        "/scan - Market watches\n\n"
        "Automatic hourly accuracy reports.\n"
        "Experimental forecasts.\n"
        "No automated trades."
    )


def handle_command(command):
    command = command.strip().lower()
    command = command.split()[0] if command else ""
    command = command.split("@")[0]

    if command in ("/start", "/help"):
        send(help_menu())

    elif command == "/status":
        send(status())

    elif command == "/accuracy":
        send(accuracy())

    elif command in (
        "/predict", "/updown", "/btc",
        "/eth", "/sol", "/xrp", "/doge",
        "/gold", "/silver", "/oil",
        "/flip", "/best", "/combo",
        "/early", "/fakeout", "/exit",
        "/performance", "/gaps", "/scan"
    ):
        with lock:
            if command not in pending:
                if len(pending) >= 20:
                    queued = False
                else:
                    pending.append(command)
                    queued = True
            else:
                queued = True

        if queued:
            send(
                VERSION + " | REQUEST RECEIVED\n"
                + command
                + "\nProcessing during next scan."
            )
        else:
            send("Command queue full. Try again later.")

    else:
        send("Unknown command. Send /help.")


def telegram_worker():
    state = DATA / "telegram.json"
    offset = load(state).get("offset", 0)

    while True:
        try:
            updates = telegram("getUpdates", {
                "offset": offset,
                "timeout": 25,
                "allowed_updates": ["message"],
                "limit": 20
            })

            for update in updates:
                message = update.get("message", {})
                chat_id = str(
                    message.get("chat", {}).get("id")
                )

                if chat_id == CHAT:
                    age = time.time() - message.get(
                        "date", 0
                    )

                    if 0 <= age <= 900:
                        command = message.get("text", "")

                        if command:
                            handle_command(command)

                offset = update["update_id"] + 1
                save(state, {"offset": offset})

        except Exception:
            print(
                "Telegram polling error; retrying",
                flush=True
            )
            time.sleep(5)


def report_worker():
    state = DATA / "v9_report.json"
    last = load(state).get("last", time.time())

    while True:
        if time.time() - last >= REPORT_INTERVAL:
            try:
                send(accuracy())
                last = time.time()
                save(state, {"last": last})
            except Exception:
                print("Report delivery failed", flush=True)

        time.sleep(15)


def fetch(ref):
    url = (
        REPO + ref
        + "/.github/workflows/blank.yml"
    )

    with urllib.request.urlopen(
        url, timeout=30
    ) as response:
        return response.read().decode()


def shell_block(source):
    return textwrap.dedent(
        source.split(
            "        run: |\n", 1
        )[1].split(
            "\n      - name: Save intelligence history",
            1
        )[0]
    )


v7 = (
    ROOT / ".github/workflows/blank.yml"
).read_text()

if "MAX_AUTO_ALERTS" not in v7:
    raise RuntimeError("Expected V7 scanner")

v3 = fetch(PIN)

if SHADOW:
    # Disable original scanner Telegram delivery.
    # Fail closed if the expected send function is absent.
    import re

    pattern = (
        r"(?m)^(\s*)def send\(([^\n]*)\):\s*$"
    )

    def mute(match):
        indent = match.group(1)
        return (
            match.group(0)
            + "\n" + indent + "    return"
        )

    v3, count = re.subn(
        pattern, mute, v3, count=1
    )

    if count != 1:
        raise RuntimeError(
            "Shadow delivery guard could not be installed"
        )

source_dir = WORK / ".github/workflows"
source_dir.mkdir(parents=True, exist_ok=True)

(source_dir / "blank.yml").write_text(v3)

script = shell_block(v7)

# Replace the old command polling section.
# The independent Telegram worker is the only poller.

start_marker = 'state = Path(".doom6/telegram.json")'
end_marker = 'source = Path('

if (
    start_marker not in script
    or end_marker not in script
):
    raise RuntimeError(
        "Scanner command boundaries changed"
    )

start = script.index(start_marker)
end = script.index(end_marker, start)

script = (
    script[:start]
    + 'commands = json.loads('
    + 'os.environ.get("V9_REQUESTS", "[]"))\n'
    + 'offset = 0\n\n'
    + script[end:]
)

# Prevent the legacy scanner from overwriting
# the independent Telegram worker's offset.

script = script.replace(
    "cp /tmp/doom6-offset.json .doom6/telegram.json",
    ":"
)

if not SHADOW:
    threading.Thread(
        target=telegram_worker,
        daemon=True
    ).start()

    threading.Thread(
        target=report_worker,
        daemon=True
    ).start()

    send(
        VERSION + " | ONLINE\n\n"
        "Independent Telegram command listener active.\n"
        f"Scan interval target: {INTERVAL} seconds.\n"
        "Hourly accuracy reporting enabled.\n"
        "No automated trades."
    )

print(
    VERSION,
    "started; shadow mode:",
    SHADOW,
    flush=True
)

while True:
    started = time.monotonic()

    with lock:
        runtime["running"] = True
        batch = pending[:5]
        del pending[:5]

    env = dict(os.environ)
    env["V9_REQUESTS"] = json.dumps(batch)

    success = False

    try:
        result = subprocess.run(
            ["bash", "-e", "-c", script],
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
        print("Scan timeout", flush=True)

    except Exception:
        print("Scan execution error", flush=True)

    with lock:
        runtime["running"] = False
        runtime["last_scan"] = now()

        runtime["last_duration"] = round(
            time.monotonic() - started, 1
        )

        if success:
            runtime["scans"] += 1
        else:
            runtime["errors"] += 1

    if not success and batch:
        try:
            send(
                VERSION + " | REQUEST FAILED\n"
                "Scan did not complete.\n"
                "Please retry: "
                + ", ".join(batch)
            )
        except Exception:
            pass

    elapsed = time.monotonic() - started

    time.sleep(max(5, INTERVAL - elapsed))
