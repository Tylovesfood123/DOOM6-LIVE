
import os
import json
import time
import math
import re
import threading
import subprocess
import textwrap
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

VERSION = "DOOM V10.0"

ROOT = Path(__file__).resolve().parent

REPO = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "4ec80e363da9f4f47281cd9ddc4f65632050516d"

SHADOW = os.getenv("DOOM_SHADOW_MODE", "1") != "0"

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT = os.getenv("TELEGRAM_CHAT_ID", "").strip()

INTERVAL = max(
    60,
    int(os.getenv("SCAN_INTERVAL_SECONDS", "120"))
)

REPORT_INTERVAL = 3600

if not SHADOW and (not TOKEN or not CHAT):
    raise RuntimeError("Missing Telegram configuration")

WORK = Path(
    os.getenv("DOOM_DATA_DIR", "/app/data")
).resolve()

WORK = WORK / (
    "v10-test" if SHADOW else "v10-live"
)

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
        value = json.loads(Path(path).read_text())
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def save(path, value):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value))
    os.replace(tmp, path)


def telegram(method, payload):
    if SHADOW:
        raise RuntimeError("Telegram disabled")

    url = (
        "https://api.telegram.org/bot"
        + TOKEN + "/" + method
    )

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}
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
        print(message, flush=True)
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
        and p.get("model") == "V10"
        and p.get("outcome") in ("UP", "DOWN")
    ]

    total = len(evaluated)

    wins = sum(
        p.get("correct") is True
        for p in evaluated
    )

    rate = (
        f"{wins / total:.1%}"
        if total else "Collecting data"
    )

    assets = {}
    buckets = {}
    brier = []

    for p in evaluated:
        asset = p.get("asset", "UNKNOWN")

        group = assets.setdefault(asset, [0, 0])
        group[0] += 1
        group[1] += int(p.get("correct") is True)

        confidence = p.get("confidence", 0.5)

        if confidence >= 0.80:
            bucket = "80-85%"
        elif confidence >= 0.70:
            bucket = "70-79%"
        elif confidence >= 0.60:
            bucket = "60-69%"
        else:
            bucket = "Below 60%"

        group = buckets.setdefault(bucket, [0, 0])
        group[0] += 1
        group[1] += int(p.get("correct") is True)

        probability = p.get("up")

        if isinstance(probability, (float, int)):
            outcome = int(p["outcome"] == "UP")
            brier.append((probability - outcome) ** 2)

    lines = [
        VERSION + " | ACCURACY",
        now(),
        "",
        f"Evaluated: {total}",
        f"Correct: {wins}",
        f"Incorrect: {total - wins}",
        f"Directional accuracy: {rate}"
    ]

    if brier:
        lines.append(
            f"Brier score: {sum(brier)/len(brier):.4f}"
        )
        lines.append("Lower Brier score is better.")

    lines.extend(["", "BY ASSET"])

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

    lines.extend(["", "BY CONFIDENCE"])

    for bucket, values in sorted(buckets.items()):
        count, correct = values

        lines.append(
            f"{bucket}: {correct}/{count} "
            f"({correct/count:.0%})"
        )

    lines.extend([
        "",
        "V10 forecasts only.",
        "Flat and unresolved outcomes excluded.",
        "Overlapping forecasts may be correlated.",
        "Confidence is experimental.",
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
        + f"\nTest mode: {SHADOW}"
        + "\nVolatility-adjusted forecasts enabled."
        + "\nHourly accuracy reports enabled."
        + "\nNo automated trades."
    )


def help_menu():
    return (
        VERSION + " | COMMAND CENTER\n\n"
        "/status - System health\n"
        "/accuracy - Model performance\n"
        "/predict - Directional forecasts\n"
        "/updown - UP/DOWN rankings\n"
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

    if not command.startswith("/"):
        command = "/" + command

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
            print("Telegram polling retry", flush=True)
            time.sleep(5)


def report_worker():
    path = DATA / "v10_report.json"
    last = load(path).get("last", time.time())

    while True:
        if time.time() - last >= REPORT_INTERVAL:
            try:
                send(accuracy())
                last = time.time()
                save(path, {"last": last})

            except Exception:
                print("Report delivery retry", flush=True)

        time.sleep(15)


def fetch_original():
    url = REPO + PIN + "/.github/workflows/blank.yml"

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

    raise RuntimeError("Unable to retrieve scanner")


def shell_block(source):
    return textwrap.dedent(
        source.split(
            "        run: |\n", 1
        )[1].split(
            "\n      - name: Save intelligence history",
            1
        )[0]
    )


V10_FORECAST = r'''
def forecast(asset, d):
    if not d:
        return None

    age = time.time() - d["timestamp"]

    if not 0 <= age <= 120:
        return None

    sigma = d["sigma"]

    if not math.isfinite(sigma) or sigma <= 0:
        return None

    try:
        fast = math.log1p(d["m1"]) / sigma

        medium = math.log1p(d["m3"]) / (
            sigma * math.sqrt(3)
        )

        slow = math.log1p(d["m5"]) / (
            sigma * math.sqrt(5)
        )

    except (ValueError, ZeroDivisionError):
        return None

    if not all(
        math.isfinite(x)
        for x in (fast, medium, slow)
    ):
        return None

    fast = max(-3.0, min(3.0, fast))
    medium = max(-3.0, min(3.0, medium))
    slow = max(-3.0, min(3.0, slow))

    aligned = (
        fast > 0 and medium > 0 and slow > 0
    ) or (
        fast < 0 and medium < 0 and slow < 0
    )

    score = (
        0.45 * fast
        + 0.35 * medium
        + 0.20 * slow
    )

    if not aligned:
        score *= 0.45

    signal, side = pattern(d)

    score = max(-2.0, min(2.0, score))

    p = cdf(score * 0.65)
    p = max(0.15, min(0.85, p))

    direction = "NEUTRAL"

    if p >= 0.55:
        direction = "UP"
    elif p <= 0.45:
        direction = "DOWN"

    return {
        "asset": asset,
        "direction": direction,
        "up": p,
        "down": 1-p,
        "confidence": max(p, 1-p),
        "price": d["spot"],
        "timestamp": d["timestamp"],
        "target": d["timestamp"] + 900,
        "source": d["source"],
        "m1": d["m1"],
        "m3": d["m3"],
        "m5": d["m5"],
        "sigma": sigma,
        "aligned": aligned,
        "pattern": signal or "NONE",
        "model": "V10",
        "momentum_score": score
    }

'''


def prepare():
    wrapper = (
        ROOT / ".github/workflows/blank.yml"
    ).read_text()

    if "MAX_AUTO_ALERTS" not in wrapper:
        raise RuntimeError("Intelligence wrapper missing")

    original = fetch_original()

    if SHADOW:
        pattern = (
            r"(?m)^([ \t]*)"
            r"def send\(([^\n]*)\):[ \t]*$"
        )

        def mute(match):
            return (
                match.group(0)
                + "\n"
                + match.group(1)
                + "    return"
            )

        original, count = re.subn(
            pattern, mute, original, count=1
        )

        if count != 1:
            raise RuntimeError("Safety guard missing")

    source_dir = WORK / ".github/workflows"
    source_dir.mkdir(parents=True, exist_ok=True)

    (source_dir / "blank.yml").write_text(original)

    script = shell_block(wrapper)

    start_marker = 'state = Path(".doom6/telegram.json")'
    end_marker = "source = Path("

    if start_marker not in script:
        raise RuntimeError("Polling boundary missing")

    start = script.index(start_marker)
    end = script.index(end_marker, start)

    replacement = (
        'commands = json.loads('
        'os.environ.get("V10_REQUESTS", "[]"))\n'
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
        raise RuntimeError("Offset boundary missing")

    script = script.replace(offset_copy, ":")

    forecast_start = "def forecast(asset, d):"
    forecast_end = "def render(p):"

    if forecast_start not in script:
        raise RuntimeError("Forecast boundary missing")

    start = script.index(forecast_start)
    end = script.index(forecast_end, start)

    script = (
        script[:start]
        + V10_FORECAST.strip()
        + "\n\n"
        + script[end:]
    )

    script = script.replace(
        "v7_predictions.json",
        "v10_predictions.json"
    )

    script = script.replace(
        "AUTO_THRESHOLD = 0.70",
        "AUTO_THRESHOLD = 0.72"
    )

    script = script.replace(
        "FLIP_THRESHOLD = 0.65",
        "FLIP_THRESHOLD = 0.68"
    )

    script = script.replace(
        "MAX_AUTO_ALERTS = 3",
        "MAX_AUTO_ALERTS = 2"
    )

    script = script.replace(
        "DOOM6 V7 |",
        "DOOM V10 |"
    )

    if 'telegram("getUpdates"' in script:
        raise RuntimeError("Duplicate poller detected")

    if SHADOW:
        script = script.replace(
            "def send(message):",
            "def send(message):\n    return",
            1
        )

    subprocess.run(
        ["bash", "-n"],
        input=script,
        text=True,
        check=True
    )

    wrapper_python = script.split(
        "python3 - <<'PY'\n", 1
    )[1].split("\nPY\n", 1)[0]

    compile(
        wrapper_python,
        "doom_v10_wrapper",
        "exec"
    )

    compile(
        V10_FORECAST,
        "doom_v10_forecast",
        "exec"
    )

    print(
        "V10 model and wrapper syntax checks passed",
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
            "Volatility-adjusted momentum enabled.\n"
            "Independent command listener active.\n"
            f"Scan interval: {INTERVAL}s\n"
            "Hourly accuracy reports enabled.\n"
            "No automated trades."
        )
    except Exception:
        print("Startup notification failed", flush=True)

print(
    VERSION,
    "started",
    "test mode:", SHADOW,
    "interval:", INTERVAL,
    flush=True
)

consecutive_errors = 0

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
    env["V10_REQUESTS"] = json.dumps(batch)

    if SHADOW:
        env.pop("TELEGRAM_BOT_TOKEN", None)
        env.pop("TELEGRAM_CHAT_ID", None)
        env["BOT_TOKEN"] = "test-disabled"
        env["CHAT_ID"] = "test-disabled"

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
        print("Scan timed out", flush=True)

    except Exception:
        print("Scan execution failed", flush=True)

    with LOCK:
        RUNTIME["running"] = False
        RUNTIME["last_scan"] = now()

        RUNTIME["duration"] = round(
            time.monotonic() - started, 1
        )

        if success:
            RUNTIME["scans"] += 1
            consecutive_errors = 0
        else:
            RUNTIME["errors"] += 1
            consecutive_errors += 1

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

    delay = INTERVAL

    if consecutive_errors:
        delay = min(
            900,
            INTERVAL * (
                2 ** min(consecutive_errors, 3)
            )
        )

    time.sleep(max(5, delay - elapsed))
