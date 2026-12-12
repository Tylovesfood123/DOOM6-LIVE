
import math
import time
import statistics
import json

VERSION = "DOOM V4 ADAPTIVE INTELLIGENCE"

MIN_CANDLES = 30
MIN_EDGE = 0.08
MAX_SPREAD = 0.05
FEE_BUFFER = 0.03
BASIS_BUFFER = 0.0005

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


def log(*args):
    print(VERSION, *args, flush=True)


def normal_cdf(value):
    return 0.5 * (
        1 + math.erf(value / math.sqrt(2))
    )


def clamp(value, low, high):
    return max(low, min(high, value))


def historical_candles(engine, asset):

    pair = PAIRS.get(asset)

    if not pair:
        raise ValueError("Unsupported asset")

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
        raise ValueError("Insufficient history")

    if time.time() - history[-1][0] > 150:
        raise ValueError("Stale history")

    for previous, current in zip(
        history, history[1:]
    ):

        if current[0] - previous[0] != 60:
            raise ValueError("Historical gaps")

    return history


def market_context(history, price):

    closes = [row[1] for row in history]

    returns = [
        math.log(b / a)
        for a, b in zip(closes, closes[1:])
    ]

    long_vol = max(
        statistics.stdev(returns),
        0.0001
    )

    short_vol = max(
        statistics.stdev(returns[-15:]),
        0.0001
    )

    volatility = max(long_vol, short_vol)

    m1 = math.log(closes[-1] / closes[-2])
    m3 = math.log(closes[-1] / closes[-4])
    m5 = math.log(closes[-1] / closes[-6])
    m15 = math.log(closes[-1] / closes[-16])

    live_change = math.log(price / closes[-1])

    momentum = (
        0.35 * m1
        + 0.30 * m3 / math.sqrt(3)
        + 0.20 * m5 / math.sqrt(5)
        + 0.15 * m15 / math.sqrt(15)
    )

    strength = momentum / volatility

    acceleration = (
        m1 - m5 / 5
    ) / volatility

    volatility_ratio = short_vol / long_vol

    if volatility_ratio > 1.8:
        regime = "HIGH VOLATILITY"

    elif m1 * m5 < 0 and abs(m1) > volatility:
        regime = "POSSIBLE REVERSAL"

    elif strength > 0.35:
        regime = "UPTREND"

    elif strength < -0.35:
        regime = "DOWNTREND"

    else:
        regime = "CONSOLIDATION"

    if m1 * m15 < 0 and abs(m15) > volatility:
        if regime != "HIGH VOLATILITY":
            regime = "PULLBACK OR REVERSAL"

    return {
        "momentum_1m": m1,
        "momentum_3m": m3,
        "momentum_5m": m5,
        "momentum_15m": m15,
        "live_change": live_change,
        "weighted_momentum": momentum,
        "trend_strength": strength,
        "acceleration": acceleration,
        "volatility": volatility,
        "volatility_ratio": volatility_ratio,
        "regime": regime
    }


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

    if len(history) < MIN_CANDLES:
        raise ValueError("Insufficient candles")

    context = market_context(
        history, price
    )

    volatility = context["volatility"]

    minutes = seconds / 60

    distance = math.log(price / strike)

    drift = clamp(
        context["weighted_momentum"] * 0.25,
        -volatility * 0.35,
        volatility * 0.35
    )

    regime = context["regime"]

    if regime in (
        "POSSIBLE REVERSAL",
        "PULLBACK OR REVERSAL",
        "HIGH VOLATILITY"
    ):
        drift *= 0.25

    elif regime == "CONSOLIDATION":
        drift *= 0.10

    scenarios = []

    for drift_factor in (-1, 0, 1):

        for vol_factor in (1, 1.5, 2):

            for basis in (
                -BASIS_BUFFER,
                0,
                BASIS_BUFFER
            ):

                sigma = (
                    volatility
                    * vol_factor
                    * math.sqrt(minutes)
                )

                z = (
                    distance
                    + basis
                    + drift * drift_factor * minutes
                ) / sigma

                scenarios.append(
                    normal_cdf(z)
                )

    central = normal_cdf(
        (
            distance + drift * minutes
        ) / (
            volatility * math.sqrt(minutes)
        )
    )

    context.update({
        "up_probability": central,
        "up_conservative": min(scenarios),
        "down_conservative": 1 - max(scenarios),
        "distance_pct": (
            price / strike - 1
        ) * 100,
        "seconds_remaining": seconds,
        "calibrated": False,
        "scenario_count": len(scenarios)
    })

    return context


def evaluate_entry(model, books):

    candidates = []
    diagnostics = []

    for side in ("yes", "no"):

        direction = (
            "UP" if side == "yes"
            else "DOWN"
        )

        sign = 1 if side == "yes" else -1

        book = books.get(side)

        if not book:

            diagnostics.append({
                "direction": direction,
                "reason": "No executable book"
            })

            continue

        ask = float(book["ask"])
        bid = float(book["bid"])
        size = float(book["size"])

        if not all(
            math.isfinite(x)
            for x in (ask, bid, size)
        ) or not 0 < bid <= ask < 1:

            diagnostics.append({
                "direction": direction,
                "reason": "Invalid quote"
            })

            continue

        spread = ask - bid

        probability = model[
            "up_conservative"
            if side == "yes"
            else "down_conservative"
        ]

        break_even = ask + FEE_BUFFER

        edge = probability - break_even

        strength = (
            sign * model["trend_strength"]
        )

        regime = model["regime"]

        required_edge = MIN_EDGE

        if regime == "HIGH VOLATILITY":
            required_edge += 0.04

        if regime in (
            "POSSIBLE REVERSAL",
            "PULLBACK OR REVERSAL"
        ):
            required_edge += 0.03

        if strength < -0.5:
            required_edge += 0.04

        reasons = []

        if size < 1:
            reasons.append("Insufficient liquidity")

        if spread > MAX_SPREAD:
            reasons.append("Spread too wide")

        if edge < required_edge:
            reasons.append("Insufficient scenario edge")

        item = {
            "side": side,
            "direction": direction,
            "probability": probability,
            "ask": ask,
            "bid": bid,
            "spread": spread,
            "liquidity": size,
            "break_even": break_even,
            "estimated_edge": edge,
            "required_edge": required_edge,
            "regime": regime,
            "trend_strength": strength,
            "reasons": reasons
        }

        diagnostics.append(item)

        if not reasons:

            candidate = dict(item)

            candidate["signal"] = "PAPER CANDIDATE"

            candidates.append(candidate)

    log(
        "DECISION DIAGNOSTICS",
        json.dumps(diagnostics)
    )

    if not candidates:

        summaries = []

        for item in diagnostics:

            direction = item["direction"]

            if "ask" not in item:

                summaries.append(
                    direction + ": " + item["reason"]
                )

                continue

            summaries.append(
                f"{direction}: "
                f"ask {item['ask']:.1%}, "
                f"spread {item['spread']:.1%}, "
                f"size {item['liquidity']:g}, "
                f"edge {item['estimated_edge']:+.1%}, "
                f"required {item['required_edge']:.1%}. "
                + ", ".join(item["reasons"])
            )

        return {
            "signal": "SKIP",
            "regime": model["regime"],
            "diagnostics": diagnostics,
            "reason": (
                "Regime: " + model["regime"]
                + "\n"
                + "\n".join(summaries)
            )
        }

    best = max(
        candidates,
        key=lambda item: item["estimated_edge"]
    )

    best["diagnostics"] = diagnostics

    return best


def evaluate_position(model, side, book):

    if side not in ("yes", "no") or not book:

        return {
            "signal": "UNVERIFIED",
            "reason": "Position or quote unavailable"
        }

    bid = float(book["bid"])

    if not math.isfinite(bid) or not 0 < bid < 1:

        return {
            "signal": "UNVERIFIED",
            "reason": "Invalid exit quote"
        }

    if side == "yes":

        lower = model["up_conservative"]
        upper = 1 - model["down_conservative"]

    else:

        lower = model["down_conservative"]
        upper = 1 - model["up_conservative"]

    exit_value = max(
        0,
        bid - FEE_BUFFER
    )

    if upper + MIN_EDGE < exit_value:
        signal = "PAPER EXIT"

    elif lower > exit_value + MIN_EDGE:
        signal = "PAPER STAY"

    else:
        signal = "UNCERTAIN"

    return {
        "signal": signal,
        "scenario_lower": lower,
        "scenario_upper": upper,
        "estimated_exit_value": exit_value,
        "regime": model["regime"],
        "calibrated": False
    }


def combo_bounds(probabilities):

    if not probabilities:
        raise ValueError("No selected legs")

    for lower, upper in probabilities:

        if not 0 <= lower <= upper <= 1:
            raise ValueError("Invalid probability")

    lower = max(
        0,
        sum(p[0] for p in probabilities)
        - len(probabilities) + 1
    )

    upper = min(
        p[1] for p in probabilities
    )

    return {
        "lower": lower,
        "upper": upper,
        "signal": "UNVERIFIED",
        "reason": (
            "Dependence and combo quote "
            "not established"
        )
    }


def record_prediction(
    ticker,
    asset,
    strike,
    expiry,
    model,
    decision
):

    record = {
        "event": "DOOM_PREDICTION",
        "version": VERSION,
        "timestamp": time.time(),
        "ticker": ticker,
        "asset": asset,
        "strike": strike,
        "expiry": expiry,
        "up_probability": model["up_probability"],
        "regime": model["regime"],
        "signal": decision["signal"],
        "direction": decision.get("direction"),
        "calibrated": False
    }

    log(json.dumps(record))

    return record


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
        model, books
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

    rising = [
        (now - (61 - i) * 60, 100 + i * 0.05)
        for i in range(61)
    ]

    falling = [
        (now - (61 - i) * 60, 103 - i * 0.05)
        for i in range(61)
    ]

    up = probability_model(
        rising, 103, 102, 300
    )

    down = probability_model(
        falling, 100, 101, 300
    )

    assert up["up_probability"] > 0.5
    assert down["up_probability"] < 0.5

    books = {
        "yes": {
            "ask": 0.50,
            "bid": 0.48,
            "size": 100
        },
        "no": {
            "ask": 0.52,
            "bid": 0.50,
            "size": 100
        }
    }

    assert evaluate_entry(
        up, books
    ).get("direction") == "UP"

    assert evaluate_entry(
        down, books
    ).get("direction") == "DOWN"

    assert evaluate_entry(
        up, {}
    )["signal"] == "SKIP"

    assert not up["calibrated"]

    bounds = combo_bounds([
        (0.8, 0.9),
        (0.7, 0.8)
    ])

    assert abs(bounds["lower"] - 0.5) < 0.000001

    assert bounds["upper"] == 0.8

    log("SELF TEST PASSED")
    log("ADAPTIVE INTELLIGENCE TEST PASSED")


if __name__ == "__main__":
    self_test()
