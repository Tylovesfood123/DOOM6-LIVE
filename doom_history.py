import math
import time
import statistics

PAIRS = {
    "BTC": "XBTUSD",
    "ETH": "ETHUSD",
    "SOL": "SOLUSD",
    "XRP": "XRPUSD",
    "DOGE": "DOGEUSD",
    "BNB": "BNBUSD",
    "ZEC": "ZECUSD",
    "NEAR": "NEARUSD",
    "HYPE": "HYPEUSD"
}


def historical_candles(ctx, asset):
    data = ctx["request_json"](
        "https://api.kraken.com/0/public/OHLC",
        params={
            "pair": PAIRS[asset],
            "interval": 1
        }
    )

    if data.get("error"):
        raise ValueError("Kraken feed unavailable")

    rows = next(
        v for k, v in data["result"].items()
        if k != "last"
    )

    rows = rows[:-1]

    if len(rows) < 60:
        raise ValueError("Insufficient history")

    if time.time() - float(rows[-1][0]) > 180:
        raise ValueError("Stale market data")

    return rows[-120:]


def probability_model(history, price, strike, seconds):
    closes = [float(row[4]) for row in history]

    if len(closes) < 60:
        raise ValueError("Insufficient candles")

    if min(closes + [price, strike, seconds]) <= 0:
        raise ValueError("Invalid market data")

    returns = [
        math.log(b / a)
        for a, b in zip(closes[:-1], closes[1:])
    ]

    vol = max(
        statistics.stdev(returns[-60:]),
        0.00001
    )

    m1 = math.log(closes[-1] / closes[-2])
    m5 = math.log(closes[-1] / closes[-6])
    live = math.log(price / closes[-1])

    acceleration = (m1 - m5 / 5) / vol

    horizon = max(seconds / 60, 0.05)

    drift = max(
        -vol,
        min(vol, m5 / 5)
    )

    z = (
        math.log(price / strike)
        + drift * horizon
    ) / (vol * math.sqrt(horizon))

    up = 0.5 * (
        1 + math.erf(z / math.sqrt(2))
    )

    up = max(0.01, min(0.99, up))

    if abs(m5) > vol * math.sqrt(5):
        regime = "TRENDING"
    else:
        regime = "RANGING"

    return {
        "up": up,
        "down": 1 - up,
        "volatility": vol,
        "momentum_1m": m1,
        "momentum_5m": m5,
        "live_change": live,
        "acceleration": acceleration,
        "regime": regime
    }
