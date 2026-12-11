
import urllib.request
import tempfile
import time
import math
from pathlib import Path
from datetime import datetime, timezone
from doom_screenshot import read_image, report

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "bc6e614a4a7106b0fdbdb527b87d418aa5d28e4e"

PHOTO_HISTORY = {}

MAX_FORECAST_AGE = 120

MIN_SCORE = 0.70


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

    market_direction = (
        "UP" if row["up"] > row["down"] else
        "DOWN" if row["down"] > row["up"] else
        "NEUTRAL"
    )

    agreement = (
        "Same direction"
        if direction == market_direction
        else "Different directions"
    )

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
        f"Model reference: {p.get('price', 'Unknown')}",
        f"Feed: {p.get('source', 'Unknown')}",
        f"Data age: {age}s",
        f"Model target: {target}",
        f"Pattern: {p.get('pattern', 'Unknown')}",
        f"Market comparison: {agreement}"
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
                "Warning: Short-term momentum conflict."
            )

    if score < MIN_SCORE:
        lines.append(
            "Signal quality: WAIT - weak model score."
        )
    else:
        lines.append(
            "Signal quality: Elevated directional score."
        )

    lines.extend([
        "Contract decision: WAIT",
        "Contract settlement odds not verified."
    ])

    return lines


def combined_report(rows):
    lines = [
        "DOOM | SCREENSHOT V4",
        "COMBINED MARKET INTELLIGENCE",
        ""
    ]

    for row in rows:
        lines.extend([
            row["asset"],
            f'Market UP: {row["up"]}%',
            f'Market DOWN: {row["down"]}%',
            f'Strike: {row.get("strike")}',
            f'Screenshot price: {row.get("current")}',
            f'Expiry: {row.get("expiry") or "Unknown"}'
        ])

        strike = row.get("strike")
        current = row.get("current")

        if strike is not None and current is not None:
            lines.append(
                f"Strike distance: {current-strike:+.8g}"
            )

        lines.append("")

        lines.extend(
            independent_analysis(row)
        )

        lines.append("")

    if not rows:
        lines.extend([
            "Market recognition unsuccessful.",
            "Send one complete original screenshot.",
            ""
        ])

    lines.extend([
        "Screenshot freshness: Unverified.",
        "Model horizon may differ from expiry.",
        "Experimental, uncalibrated scores.",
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

        send("DOOM | Analyzing screenshot...")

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
            "DOOM | Screenshot analysis failed. "
            "Try again with one clear screenshot."
        )


def install_photo_hook(code, filename, mode):
    old = 'handle(message.get("text", ""))'

    new = (
        'if message.get("photo"):\n'
        '                        screenshot_handler(message)\n'
        '                    else:\n'
        '                        handle(message.get("text", ""))'
    )

    if isinstance(code, str) and old in code:
        if code.count(old) != 1:
            raise RuntimeError("Photo hook mismatch")

        code = code.replace(old, new, 1)

        print(
            "DOOM V4 photo hook installed",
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

exec(
    original_compile(source, __file__, "exec"),
    globals()
)
