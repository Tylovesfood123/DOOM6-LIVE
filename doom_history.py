
import math
import time
import statistics

VERSION = "DOOM HISTORICAL ENGINE V1"

MIN_CANDLES = 30
MIN_EDGE = 0.08
MAX_SPREAD = 0.05
FEE_BUFFER = 0.03

PAIRS = {
    "BTC": "XBTUSD",
    "ETH": "ETHUSD",
    "SOL": "SOLUSD",
    "XRP": "XRPUSD",
    "DOGE": "DOGEUSD",
    "NEAR": "NEARUSD",
    "ZEC": "ZECUSD",
    "HYPE": "HYPEUSD",
    "ADA": "ADAUSD",
    "AVAX": "AVAXUSD",
    "LTC": "LTCUSD"
}


def normal_cdf(value):

    return 0.5 * (
        1 + math.erf(value / math.sqrt(2))
    )


def historical_candles(engine, asset):

    pair = PAIRS.get(asset)

    if not pair:
        raise ValueError("Unsupported price feed")

    data = engine["request_json"](
        "https://api.kraken.com/0/public/OHLC",
        "kraken",
        {
            "pair": pair,
            "interval": 1,
            "since": int(time.time()) - 7200
        }
    )

    if data.get("error"):
        raise RuntimeError("Historical feed error")

    candles = {}

    for key, rows in data.get("result", {}).items():

        if key == "last":
            continue

        for row in rows:

            if len(row) < 8:
                continue

            stamp = int(row[0])
            close = float(row[4])

            if not math.isfinite(close):
                continue

            if close <= 0:
                continue

            if stamp + 60 > time.time():
                continue

            candles[stamp] = close

    history = sorted(candles.items())[-61:]

    if len(history) < MIN_CANDLES:
        raise ValueError("Insufficient candles")

    if time.time() - history[-1][0] > 150:
        raise ValueError("Historical data stale")

    for previous, current in zip(
        history, history[1:]
    ):

        if current[0] - previous[0] != 60:
            raise ValueError("Historical data gaps")

    return history


def probability_model(
    history,
    price,
    strike,
    seconds
):

    if not all(
        math.isfinite(x)
        for x in (price, strike, seconds)
    ):
        raise ValueError("Invalid model input")

    if min(price, strike, seconds) <= 0:
        raise ValueError("Invalid model input")

    closes = [
        item[1]
        for item in history
    ]

    returns = [
        math.log(current / previous)
        for previous, current in zip(
            closes, closes[1:]
        )
    ]

    if len(returns) < MIN_CANDLES - 1:
        raise ValueError("Insufficient returns")

    volatility = max(
        statistics.stdev(returns),
        statistics.stdev(returns[-15:]),
        0.0001
    )

    momentum_1m = math.log(
        closes[-1] / closes[-2]
    )

    momentum_3m = math.log(
        closes[-1] / closes[-4]
    )

    momentum_5m = math.log(
        closes[-1] / closes[-6]
    )

    drift = statistics.mean(
        returns[-10:]
    ) * 0.25

    minutes = seconds / 60

    distance = math.log(
        price / strike
    )

    estimates = []

    for drift_factor in (-1, 0, 1):

        for volatility_factor in (1, 1.5, 2):

            sigma = (
                volatility
                * volatility_factor
                * math.sqrt(minutes)
            )

            z = (
                distance
                + drift * drift_factor * minutes
            ) / sigma

            estimates.append(normal_cdf(z))

    return {
        "up_probability": normal_cdf(
            (
                distance + drift * minutes
            ) / (
                volatility * math.sqrt(minutes)
            )
        ),
        "up_conservative": min(estimates),
        "down_conservative": 1 - max(estimates),
        "momentum_1m": momentum_1m,
        "momentum_3m": momentum_3m,
        "momentum_5m": momentum_5m,
        "volatility": volatility,
        "distance_pct": (
            price / strike - 1
        ) * 100,
        "calibrated": False
    }


def evaluate_entry(model, books):

    candidates = []

    for side in ("yes", "no"):

        book = books.get(side)

        if not book:
            continue

        ask = float(book["ask"])
        bid = float(book["bid"])
        size = float(book["size"])

        if not all(
            math.isfinite(x)
            for x in (ask, bid, size)
        ):
            continue

        if not 0 < bid <= ask < 1:
            continue

        if size < 1:
            continue

        spread = ask - bid

        if spread > MAX_SPREAD:
            continue

        sign = 1 if side == "yes" else -1

        probability = model[
            "up_conservative"
            if side == "yes"
            else "down_conservative"
        ]

        aligned = all(
            sign * model[key] > 0
            for key in (
                "momentum_1m",
                "momentum_3m",
                "momentum_5m"
            )
        )

        break_even = ask + FEE_BUFFER

        edge = probability - break_even

        if not aligned:
            continue

        if edge < MIN_EDGE:
            continue

        candidates.append({
            "side": side,
            "direction": (
                "UP" if side == "yes"
                else "DOWN"
            ),
            "probability": probability,
            "ask": ask,
            "spread": spread,
            "liquidity": size,
            "break_even": break_even,
            "estimated_edge": edge,
            "signal": "PAPER CANDIDATE"
        })

    if not candidates:

        return {
            "signal": "SKIP",
            "reason": (
                "No qualifying experimental edge"
            )
        }

    return max(
        candidates,
        key=lambda item: item["estimated_edge"]
    )


def analyze(
    engine,
    asset,
    strike,
    expiry,
    books
):

    history = historical_candles(
        engine, asset
    )

    engine["fetch_price"](asset)

    latest = engine["latest"](asset)

    if not latest:

        return {
            "signal": "SKIP",
            "reason": "Live price unavailable"
        }

    stamp, price, source = latest

    if not 0 <= time.time() - stamp <= 20:

        return {
            "signal": "SKIP",
            "reason": "Live price stale"
        }

    seconds = expiry - time.time()

    if not 45 <= seconds <= 900:

        return {
            "signal": "SKIP",
            "reason": "Invalid contract window"
        }

    model = probability_model(
        history,
        float(price),
        float(strike),
        seconds
    )

    decision = evaluate_entry(
        model,
        books
    )

    return {
        "asset": asset,
        "price": price,
        "strike": strike,
        "source": source,
        "seconds_remaining": seconds,
        "candles": len(history),
        "model": model,
        "decision": decision
    }


def self_test():

    now = int(time.time()) // 60 * 60

    history = [
        (
            now - (61 - index) * 60,
            100 + index * 0.05
        )
        for index in range(61)
    ]

    model = probability_model(
        history,
        103,
        102,
        300
    )

    assert 0 <= model["up_probability"] <= 1

    assert model["up_probability"] > 0.5

    assert not model["calibrated"]

    assert evaluate_entry(
        model, {}
    )["signal"] == "SKIP"

    print(
        VERSION,
        "SELF TEST PASSED",
        flush=True
    )


if __name__ == "__main__":

    self_test()
