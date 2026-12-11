
import urllib.request

URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    "0619a427e68930f269c5f4c77fb2b55d62a450ce/"
    "doom.py"
)

with urllib.request.urlopen(
    URL, timeout=45
) as response:
    source = response.read().decode("utf-8")

source = source.replace(
    'VERSION = "DOOM V10.0"',
    'VERSION = "DOOM V10.1"'
)

marker = '''    if command == "/accuracy":
        send(accuracy())
        return'''

repair = '''

    if command in ("/updown", "/predict"):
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

        ranked = sorted(
            latest.values(),
            key=lambda p: p["confidence"],
            reverse=True
        )[:5]

        lines = [
            VERSION + " | FRESH FORECASTS",
            now()
        ]

        for p in ranked:
            lines.append(
                f"{p['asset']} | {p['direction']}\\n"
                f"Model UP: {p['up']:.0%}\\n"
                f"Model DOWN: {p['down']:.0%}\\n"
                f"Reference: {p['price']:.8g}\\n"
                f"Feed: {p['source']}\\n"
                f"Age: {int(time.time()-p['timestamp'])}s"
            )

        if not ranked:
            lines.append(
                "No fresh directional forecasts available.\\n"
                "Background scanner remains active."
            )

        lines.append(
            "Experimental model.\\n"
            "Not settlement probabilities.\\n"
            "No verified entry quote.\\n"
            "No automated trades."
        )

        send("\\n\\n".join(lines))
        return
'''

if source.count(marker) != 1:
    raise RuntimeError(
        "Recovery source validation failed"
    )

source = source.replace(
    marker,
    marker + repair,
    1
)

program = compile(
    source,
    __file__,
    "exec"
)

print(
    "DOOM V10.1 recovery syntax check passed",
    flush=True
)

exec(program, globals())
