
import urllib.request

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "0619a427e68930f269c5f4c77fb2b55d62a450ce"

with urllib.request.urlopen(
    BASE + PIN + "/doom.py",
    timeout=45
) as response:
    source = response.read().decode("utf-8")


def replace_once(old, new):
    global source

    if source.count(old) != 1:
        raise RuntimeError(
            "V10.2 compatibility check failed"
        )

    source = source.replace(old, new, 1)


replace_once(
    'VERSION = "DOOM V10.0"',
    'VERSION = "DOOM V10.2"'
)

COMMAND_CENTER = r'''

def fresh_predictions():
    ledger = load(
        DATA / "v7_forecast_log.json"
    )

    latest = {}

    for p in ledger.values():
        if not isinstance(p, dict):
            continue

        if p.get("model") != "V10":
            continue

        age = time.time() - p.get("timestamp", 0)

        if not 0 <= age <= 120:
            continue

        asset = p["asset"]

        if p["timestamp"] > latest.get(
            asset, {}
        ).get("timestamp", 0):
            latest[asset] = p

    return sorted(
        latest.values(),
        key=lambda p: p["confidence"],
        reverse=True
    )


def forecast_message(command):
    aliases = {
        "/btc": "BTC",
        "/eth": "ETH",
        "/sol": "SOL",
        "/xrp": "XRP",
        "/doge": "DOGE",
        "/gold": "GOLD",
        "/silver": "SILVER",
        "/oil": "WTI"
    }

    ranked = fresh_predictions()

    if command in aliases:
        ranked = [
            p for p in ranked
            if p["asset"] == aliases[command]
        ]

    lines = [
        VERSION + " | MARKET INTELLIGENCE",
        now()
    ]

    for p in ranked[:5]:
        target = datetime.fromtimestamp(
            p["target"], timezone.utc
        ).strftime("%H:%M:%S UTC")

        lines.append(
            f"{p['asset']} | {p['direction']}\n"
            f"Model UP: {p['up']:.0%}\n"
            f"Model DOWN: {p['down']:.0%}\n"
            f"Reference: {p['price']:.8g}\n"
            f"Pattern: {p['pattern']}\n"
            f"Feed: {p['source']}\n"
            f"Age: {int(time.time()-p['timestamp'])}s\n"
            f"Target: {target}"
        )

    if not ranked:
        lines.append(
            "NO FRESH DIRECTIONAL FORECASTS\n"
            "Background monitoring continues."
        )

    lines.append(
        "Experimental model scores.\n"
        "Not settlement probabilities.\n"
        "No verified entry quote.\n"
        "No automated trades."
    )

    return "\n\n".join(lines)


def flip_message():
    ledger = load(
        DATA / "v7_forecast_log.json"
    )

    grouped = {}

    for p in ledger.values():
        if not isinstance(p, dict):
            continue

        if p.get("model") != "V10":
            continue

        age = time.time() - p.get("timestamp", 0)

        if not 0 <= age <= 1020:
            continue

        key = (
            p.get("asset"),
            p.get("source")
        )

        grouped.setdefault(key, []).append(p)

    lines = [
        VERSION + " | DIRECTION CHANGES",
        now()
    ]

    count = 0

    for values in grouped.values():
        values.sort(
            key=lambda p: p["timestamp"]
        )

        if len(values) < 2:
            continue

        old, new = values[-2:]

        if time.time() - new["timestamp"] > 120:
            continue

        elapsed = (
            new["timestamp"] - old["timestamp"]
        )

        if not 0 < elapsed <= 900:
            continue

        if old["direction"] == new["direction"]:
            continue

        if min(
            old["confidence"],
            new["confidence"]
        ) < 0.68:
            continue

        lines.append(
            f"{new['asset']}: "
            f"{old['direction']} TO "
            f"{new['direction']}\n"
            f"Model score: "
            f"{new['confidence']:.0%}\n"
            f"Feed: {new['source']}"
        )

        count += 1

        if count >= 5:
            break

    if not count:
        lines.append(
            "NO FRESH QUALIFYING DIRECTION CHANGE"
        )

    lines.append(
        "Underlying price signals only.\n"
        "No automated trades."
    )

    return "\n\n".join(lines)


'''

replace_once(
    "def handle(text):",
    COMMAND_CENTER + "\ndef handle(text):"
)

MARKER = '''    if command == "/accuracy":
        send(accuracy())
        return'''

IMMEDIATE = r'''

    if command in (
        "/updown", "/predict",
        "/btc", "/eth", "/sol",
        "/xrp", "/doge", "/gold",
        "/silver", "/oil"
    ):
        send(forecast_message(command))
        return

    if command == "/flip":
        send(flip_message())
        return

    if command == "/health":
        send(status())
        return

'''

replace_once(
    MARKER,
    MARKER + IMMEDIATE
)

replace_once(
    '    env["V10_REQUESTS"] = json.dumps(batch)',
    '''    env["V10_REQUESTS"] = json.dumps(batch)

    print(
        VERSION,
        "queued commands:",
        batch,
        flush=True
    )'''
)

replace_once(
    '''    if not success and batch:''',
    '''    if success and batch:
        try:
            send(
                VERSION + " | SCAN COMPLETED\\n"
                + ", ".join(batch)
                + "\\nIf no detailed result arrived, "
                + "no verified opportunity was delivered. "
                + "Do not treat this as an entry signal."
            )
        except Exception:
            print(
                "Completion notification failed",
                flush=True
            )

    if not success and batch:'''
)

program = compile(
    source,
    __file__,
    "exec"
)

print(
    "DOOM V10.2 compatibility checks passed",
    flush=True
)

exec(program, globals())
