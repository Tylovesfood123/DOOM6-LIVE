import urllib.request
import tempfile
import time
import math
import threading
from pathlib import Path
from datetime import datetime, timezone

from doom_screenshot import read_image, report
import doom_guardian as guardian

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "bc6e614a4a7106b0fdbdb527b87d418aa5d28e4e"

PHOTO_HISTORY = {}
MAX_FORECAST_AGE = 120
MIN_SCORE = 0.70

GUARDIAN_INTERVAL = 30
GUARDIAN_LAST = None
GUARDIAN_LOCK = threading.Lock()
GUARDIAN_STARTED = False


def asset_key(value):
    value = str(value).upper()

    for char in ("/", "-", "_", " "):
        value = value.replace(char, "")

    aliases = {
        "GLD": "GOLD",
        "SLV": "SILVER",
        "OIL": "WTI",
        "WTIOIL": "WTI"
    }

    return aliases.get(value, value)


def find_prediction(asset):
    ledger = load(
        DATA / "v7_forecast_log.json"
    )

    candidates = []
    current_time = time.time()

    for p in ledger.values():

        if not isinstance(p, dict):
            continue

        if p.get("model") != "V10":
            continue

        if asset_key(p.get("asset")) != asset_key(asset):
            continue

        try:
            age = current_time - float(
                p["timestamp"]
            )

            if not 0 <= age <= MAX_FORECAST_AGE:
                continue

            if float(p["target"]) <= current_time:
                continue

            up = float(p["up"])
            down = float(p["down"])

            if not (
                math.isfinite(up)
                and math.isfinite(down)
                and 0 <= up <= 1
                and 0 <= down <= 1
                and abs(up + down - 1) < 0.02
            ):
                continue

            candidates.append(p)

        except (KeyError, TypeError, ValueError):
            continue

    if not candidates:
        return None

    return max(
        candidates,
        key=lambda p: float(p["timestamp"])
    )


def independent_analysis(row):
    asset = row["asset"]
    p = find_prediction(asset)

    if p is None:
        return [
            "Independent direction: WAIT",
            "Reason: No fresh model data."
        ]

    up = float(p["up"])
    down = float(p["down"])

    direction = (
        "UP" if up > down else
        "DOWN" if down > up else
        "NEUTRAL"
    )

    score = max(up, down)

    age = int(
        time.time() - float(p["timestamp"])
    )

    target = datetime.fromtimestamp(
        float(p["target"]),
        timezone.utc
    ).strftime("%H:%M:%S UTC")

    lines = [
        f"Independent direction: {direction}",
        f"Model UP: {up:.0%}",
        f"Model DOWN: {down:.0%}",
        f"Reference: {p.get('price', 'Unknown')}",
        f"Feed: {p.get('source', 'Unknown')}",
        f"Data age: {age}s",
        f"Target: {target}",
        f"Pattern: {p.get('pattern', 'Unknown')}"
    ]

    momentum = []

    for key in ("m1", "m3", "m5"):
        try:
            value = float(p[key])

            if not math.isfinite(value):
                continue

            momentum.append(value)

            lines.append(
                f"{key[1:]}m momentum: {value:+.3%}"
            )

        except (KeyError, TypeError, ValueError):
            continue

    if len(momentum) == 3:
        if momentum[0] * momentum[2] < 0:
            lines.append(
                "Warning: Momentum conflict."
            )

    if score < MIN_SCORE:
        lines.append(
            "Signal quality: WAIT"
        )
    else:
        lines.append(
            "Signal quality: Elevated score"
        )

    lines.extend([
        "Contract decision: WAIT",
        "Settlement odds not verified."
    ])

    return lines


def combined_report(rows):
    lines = [
        "DOOM V11 | SCREENSHOT INTELLIGENCE",
        ""
    ]

    for row in rows:

        lines.extend([
            row["asset"],
            f'Market UP: {row.get("up", "Unknown")}',
            f'Market DOWN: {row.get("down", "Unknown")}',
            f'Strike: {row.get("strike")}',
            f'Price: {row.get("current")}',
            f'Expiry: {row.get("expiry") or "Unknown"}',
            ""
        ])

        try:
            strike = float(row["strike"])
            current = float(row["current"])

            lines.append(
                f"Strike distance: {current-strike:+.8g}"
            )

        except (KeyError, TypeError, ValueError):
            pass

        lines.extend(
            independent_analysis(row)
        )

        lines.append("")

    if not rows:
        lines.append(
            "No recognizable markets."
        )

    lines.extend([
        "Screenshot freshness: Unverified.",
        "Model horizon may differ from expiry.",
        "Experimental model scores.",
        "Live entry quote: Unverified.",
        "No automated trades."
    ])

    return "\n".join(lines)


def screenshot_handler(message):
    try:
        photo = message["photo"][-1]

        unique = photo.get(
            "file_unique_id",
            photo["file_id"]
        )

        now_time = time.time()

        for key, stamp in list(
            PHOTO_HISTORY.items()
        ):
            if now_time - stamp > 300:
                PHOTO_HISTORY.pop(key, None)

        if unique in PHOTO_HISTORY:
            return

        if photo.get("file_size", 0) > 10000000:
            send("Screenshot too large.")
            return

        send("DOOM V11 | Analyzing screenshot...")

        info = telegram("getFile", {
            "file_id": photo["file_id"]
        })

        url = (
            "https://api.telegram.org/file/bot"
            + TOKEN + "/" + info["file_path"]
        )

        with urllib.request.urlopen(
            url, timeout=25
        ) as response:
            data = response.read(10000001)

        if len(data) > 10000000:
            send("Screenshot too large.")
            return

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "market.jpg"

            path.write_bytes(data)

            rows = read_image(path)

        send(combined_report(rows))

        PHOTO_HISTORY[unique] = time.time()

    except Exception:
        send(
            "DOOM | Screenshot analysis failed."
        )


def guardian_loop():
    global GUARDIAN_LAST

    while True:
        try:
            with GUARDIAN_LOCK:

                result = guardian.inspect_position(
                    "owner"
                )

                signature = (
                    result["state"],
                    tuple(
                        (r["ticker"], r["state"])
                        for r in result["legs"]
                    )
                )

                if signature != GUARDIAN_LAST:

                    if result["legs"]:
                        send(
                            guardian.format_position(
                                result
                            )
                        )

                    GUARDIAN_LAST = signature

        except Exception as exc:
            print(
                "Guardian:",
                type(exc).__name__,
                flush=True
            )

        time.sleep(GUARDIAN_INTERVAL)


def start_guardian():
    global GUARDIAN_STARTED

    if GUARDIAN_STARTED:
        return

    GUARDIAN_STARTED = True

    threading.Thread(
        target=guardian_loop,
        daemon=True
    ).start()

    print(
        "DOOM GUARDIAN ACTIVE",
        flush=True
    )


def guardian_command(text):
    global GUARDIAN_LAST

    parts = text.strip().split()

    if not parts:
        return False

    command = parts[0].split("@")[0].lower()

    commands = (
        "/watch",
        "/combo",
        "/positions",
        "/stopwatch",
        "/guardian"
    )

    if command not in commands:
        return False

    try:
        if command == "/guardian":
            start_guardian()

            send(
                "DOOM V11 | GUARDIAN ONLINE\n\n"
                "/watch BTC UP TICKER\n"
                "/combo BTC UP TICKER ETH DOWN TICKER\n"
                "/positions\n"
                "/stopwatch\n\n"
                "Read-only monitoring."
            )

            return True

        with GUARDIAN_LOCK:

            if command == "/stopwatch":
                guardian.clear_position("owner")
                GUARDIAN_LAST = None

                send(
                    "DOOM | Monitoring stopped."
                )

                return True

            if command == "/positions":

                result = guardian.inspect_position(
                    "owner"
                )

                send(
                    guardian.format_position(result)
                )

                return True

            args = parts[1:]

            if not args or len(args) % 3 != 0:
                send(
                    "Usage:\n"
                    "/watch BTC UP TICKER\n\n"
                    "/combo BTC UP TICKER "
                    "ETH DOWN TICKER"
                )

                return True

            if command == "/watch" and len(args) != 3:
                send(
                    "Use /combo for multiple positions."
                )

                return True

            legs = []

            for i in range(0, len(args), 3):

                legs.append({
                    "asset": args[i].upper(),
                    "side": args[i + 1].lower(),
                    "ticker": args[i + 2].upper()
                })

            guardian.save_position(
                "owner",
                legs
            )

            GUARDIAN_LAST = None

            send(
                "DOOM GUARDIAN | ACTIVE\n"
                f"Monitoring {len(legs)} position(s).\n"
                "Status-change alerts enabled."
            )

        start_guardian()

    except Exception as exc:
        send(
            "DOOM GUARDIAN | Request failed\n"
            + type(exc).__name__
        )

    return True


def install_photo_hook(code, filename, mode):

    old = 'handle(message.get("text", ""))'

    new = (
        'if message.get("photo"):\n'
        '                        screenshot_handler(message)\n'
        '                    else:\n'
        '                        if not guardian_command(message.get("text", "")):\n'
        '                            handle(message.get("text", ""))'
    )

    if isinstance(code, str) and old in code:

        if code.count(old) != 1:
            raise RuntimeError(
                "Telegram hook mismatch"
            )

        code = code.replace(old, new, 1)

        print(
            "DOOM V11 Telegram hook installed",
            flush=True
        )

    return original_compile(
        code, filename, mode
    )


original_compile = compile

with urllib.request.urlopen(
    BASE + PIN + "/doom.py",
    timeout=45
) as response:
    source = response.read().decode("utf-8")

compile = install_photo_hook

print(
    "DOOM V11 | Loading prediction engine",
    flush=True
)

exec(
    original_compile(source, __file__, "exec"),
    globals()
)
