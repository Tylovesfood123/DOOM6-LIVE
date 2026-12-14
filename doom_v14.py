
import doom_v13 as d
import time
import math
import sqlite3
import os
import statistics

d.VERSION = "DOOM V14 MARKET INTELLIGENCE"

db = sqlite3.connect(
    os.getenv("DOOM_DB", "doom_v14.sqlite")
)

db.execute("""
CREATE TABLE IF NOT EXISTS predictions (
    ticker TEXT PRIMARY KEY,
    side TEXT,
    probability REAL,
    ask REAL,
    result TEXT
)
""")
db.commit()


def scan():
    d.scan()

    for m in d.markets:
        ticker = m["ticker"]
        asset = m["_asset"]
        left = d.seconds_left(m)
        h = list(d.history[asset])

        if not 60 < left < 900 or len(h) < 12:
            continue

        if db.execute(
            "SELECT 1 FROM predictions WHERE ticker=?",
            (ticker,)
        ).fetchone():
            continue

        try:
            fresh = d.request(
                f"{d.KALSHI}/markets/{ticker}"
            )["market"]

            strike = float(fresh["floor_strike"])

            returns = [
                math.log(b / a)
                for a, b in zip(h, h[1:])
            ]

            sigma = statistics.stdev(returns)

            if sigma <= 0:
                continue

            z = math.log(h[-1] / strike) / (
                sigma * math.sqrt(left / d.INTERVAL)
            )

            p = 0.5 * (
                1 + math.erf(z / math.sqrt(2))
            )

            side = "yes" if p >= 0.5 else "no"
            prob = max(p, 1 - p)

            ask = float(fresh[side + "_ask_dollars"])

            if not 0 < ask < 1:
                continue

            fee = math.ceil(7 * ask * (1 - ask)) / 100
            edge = prob - ask - fee

            if edge < 0.10:
                continue

            db.execute(
                "INSERT INTO predictions VALUES (?,?,?,?,NULL)",
                (ticker, side, prob, ask)
            )
            db.commit()

            d.notify(
                f"{d.VERSION}\n\n"
                f"PAPER SIGNAL: {asset} {side.upper()}\n"
                f"Model estimate: {prob:.1%}\n"
                f"Contract ask: ${ask:.2f}\n"
                f"Estimated edge: {edge:.1%}\n"
                f"Remaining: {int(left)}s\n"
                f"Market: {ticker}\n\n"
                "Experimental model.\n"
                "No automatic trades."
            )

        except Exception as exc:
            print(
                "Market unavailable",
                type(exc).__name__,
                flush=True
            )

    pending = db.execute(
        "SELECT ticker,side FROM predictions "
        "WHERE result IS NULL"
    ).fetchall()

    for ticker, side in pending[:20]:
        try:
            result = d.request(
                f"{d.KALSHI}/markets/{ticker}"
            )["market"].get("result")

            if result in ("yes", "no"):
                db.execute(
                    "UPDATE predictions SET result=? "
                    "WHERE ticker=?",
                    (result, ticker)
                )
                db.commit()

        except Exception:
            pass

    n, w = db.execute(
        "SELECT count(*),sum(side=result) "
        "FROM predictions WHERE result IS NOT NULL"
    ).fetchone()

    accuracy = (w or 0) / n if n else 0

    print(
        f"V14 | Settled: {n} | "
        f"Correct: {w or 0} | "
        f"Accuracy: {accuracy:.1%}",
        flush=True
    )


if __name__ == "__main__":
    d.notify(
        "DOOM V14 MARKET INTELLIGENCE\n"
        "Paper intelligence started.\n"
        "Entry analysis enabled.\n"
        "Settlement tracking enabled."
    )

    while True:
        start = time.monotonic()

        try:
            scan()
        except Exception as exc:
            print(type(exc).__name__, flush=True)

        time.sleep(
            max(1, d.INTERVAL - (time.monotonic() - start))
        )
