
import time
import json
import urllib.request
import urllib.parse
import threading
import doom_v13 as d
import doom_v14 as intelligence
import doom_flow as flow

d.VERSION = "DOOM V15 BETA"

original_notify = d.notify
snapshot = "Scanner warming up."
performance = "No results yet."


def filtered_notify(message):
    if "UNIFIED SIGNAL" in message:
        original_notify(message)
    else:
        print(message, flush=True)


d.notify = filtered_notify


def telegram(method, params=None):
    url = (
        f"https://api.telegram.org/bot"
        f"{d.TOKEN}/{method}"
    )

    if params:
        url += "?" + urllib.parse.urlencode(params)

    with urllib.request.urlopen(url, timeout=15) as r:
        return json.load(r)


def commands():
    offset = 0

    while True:
        try:
            response = telegram(
                "getUpdates",
                {"offset": offset, "timeout": 10}
            )

            for update in response.get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message", {})

                if str(msg.get("chat", {}).get("id")) != str(d.CHAT_ID):
                    continue

                text = msg.get("text", "").lower()
                cmd = text.split(" ")[0].split("@")[0]

                if cmd in ("/scan", "/updown"):
                    original_notify(snapshot)

                elif cmd == "/accuracy":
                    original_notify(performance)

                elif cmd == "/status":
                    original_notify(
                        "DOOM V15 BETA\n\n"
                        + snapshot + "\n\n" + performance
                    )

                elif cmd == "/best":
                    original_notify(
                        "DOOM V15\n"
                        "Qualified signals are sent automatically.\n"
                        "No ranked live entries verified yet."
                    )

                elif cmd in ("/combo", "/exit"):
                    original_notify(
                        "Position analysis is not enabled yet.\n"
                        "No exit recommendation available."
                    )

                elif cmd in ("/start", "/help"):
                    original_notify(
                        "DOOM V15 COMMAND CENTER\n\n"
                        "/scan - Market observations\n"
                        "/updown - Momentum directions\n"
                        "/accuracy - Settled results\n"
                        "/status - System health\n"
                        "/best - Signal status\n\n"
                        "Paper testing only."
                    )

        except Exception as exc:
            print("COMMAND ERROR:", type(exc).__name__)
            time.sleep(10)


def refresh():
    global snapshot, performance

    lines = ["DOOM V15 | MARKET OBSERVATIONS"]

    for m in d.markets:
        asset = m["_asset"]
        h = list(d.history[asset])
        book = flow.books.get(m["ticker"])

        if len(h) < 12:
            lines.append(f"{asset} | WARMING UP")
            continue

        move = sum(h[-3:]) / 3 / (
            sum(h[-12:]) / 12
        ) - 1

        direction = (
            "UP" if move > 0.0003
            else "DOWN" if move < -0.0003
            else "WAIT"
        )

        pressure = (
            f"{book:+.1%}"
            if book is not None else "Unavailable"
        )

        lines.append(
            f"{asset} | {direction}\n"
            f"Momentum: {move:+.3%}\n"
            f"Last book reading: {pressure}"
        )

    snapshot = "\n\n".join(lines)

    rows = intelligence.db.execute(
        "SELECT side,ask,result FROM predictions "
        "WHERE result IS NOT NULL"
    ).fetchall()

    wins = sum(s == r for s, a, r in rows)
    accuracy = (
        f"{wins / len(rows):.1%}"
        if rows else "Not established"
    )

    performance = (
        "DOOM V15 | PERFORMANCE\n"
        f"Settled: {len(rows)}\n"
        f"Wins: {wins}\n"
        f"Losses: {len(rows) - wins}\n"
        f"Accuracy: {accuracy}"
    )


threading.Thread(
    target=commands, daemon=True
).start()

original_notify(
    "DOOM V15 BETA ONLINE\n\n"
    "/scan /updown /accuracy /status /help\n"
    "Paper testing enabled.\n"
    "No automatic trades."
)

while True:
    started = time.monotonic()

    try:
        intelligence.scan()
        refresh()
    except Exception as exc:
        print("SCANNER ERROR:", type(exc).__name__)

    time.sleep(
        max(1, d.INTERVAL - (time.monotonic() - started))
    )
