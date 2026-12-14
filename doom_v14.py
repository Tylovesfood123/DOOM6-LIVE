
import doom_v13 as d
import doom_flow as flow
import math
import sqlite3
import os
import statistics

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
    flow.scan_flow()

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

            momentum = (
                statistics.mean(h[-3:]) /
                statistics.mean(h[-12:]) - 1
            )

            book = flow.books.get(ticker)

            if book is None:
                continue

            if p >= 0.60 and momentum > 0 and book > 0.10:
                side = "yes"
                verdict = "UP"
                prob = p

            elif p <= 0.40 and momentum < 0 and book < -0.10:
                side = "no"
                verdict = "DOWN"
                prob = 1 - p

            else:
                print(f"{asset} | WAIT", flush=True)
                continue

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
                "DOOM V14.2 | UNIFIED SIGNAL\n\n"
                f"{asset} | {verdict}\n"
                f"Model estimate: {prob:.1%}\n"
                f"Spot: {h[-1]}\n"
                f"Strike: {strike}\n"
                f"Momentum: {momentum:+.3%}\n"
                f"Book pressure: {book:+.1%}\n"
                f"Ask: ${ask:.2f}\n"
                f"Estimated edge: {edge:.1%}\n"
                f"Remaining: {int(left)}s\n"
                f"Market: {ticker}\n\n"
                "Experimental paper signal."
            )

        except Exception as exc:
            print(asset, type(exc).__name__, flush=True)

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

    rows = db.execute(
        "SELECT side,ask,result FROM predictions "
        "WHERE result IS NOT NULL"
    ).fetchall()

    wins = sum(side == result for side, ask, result in rows)

    pnl = sum(
        (1 if side == result else 0)
        - ask
        - math.ceil(7 * ask * (1 - ask)) / 100
        for side, ask, result in rows
    )

    accuracy = wins / len(rows) if rows else 0

    print(
        f"V14.2 | Settled: {len(rows)} | "
        f"Wins: {wins} | "
        f"Accuracy: {accuracy:.1%} | "
        f"Paper PnL: ${pnl:.2f}",
        flush=True
    )
