
import os
import time
import json
import statistics
import urllib.request
import urllib.parse
from collections import defaultdict, deque
from datetime import datetime, timezone

VERSION = "DOOM V13 SUPER SCANNER"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID") or os.getenv("CHAT_ID")

INTERVAL = 10
DISCOVERY_INTERVAL = 60
MIN_MOVE = 0.0003
COOLDOWN = 90

ASSETS = {
    "BTC": "BTC-USD",
    "ETH": "ETH-USD",
    "SOL": "SOL-USD",
    "XRP": "XRP-USD",
    "DOGE": "DOGE-USD",
    "BNB": "BNB-USD",
    "NEAR": "NEAR-USD",
    "HYPE": "HYPE-USD",
    "ZEC": "ZEC-USD"
}

history = defaultdict(lambda: deque(maxlen=90))
directions = {}
last_alert = {}
markets = []
last_discovery = 0


def request(url, payload=None):
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()

    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "User-Agent": "DOOM-V13/1.0",
            "Content-Type": "application/json"
        }
    )

    with urllib.request.urlopen(req, timeout=8) as response:
        return json.loads(response.read())


def notify(message):
    print(message, flush=True)

    if not TOKEN or not CHAT_ID:
        return

    try:
        request(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            {"chat_id": CHAT_ID, "text": message}
        )
    except Exception:
        print("Telegram delivery failed", flush=True)


def discover():
    found = []
    for asset in ASSETS:
        try:
            query = urllib.parse.urlencode({
                "series_ticker": f"KX{asset}15M",
                "status": "open",
                "limit": 100
            })
            result = request(f"{KALSHI}/markets?{query}")

            for market in result.get("markets", []):
                market["_asset"] = asset
                found.append(market)

        except Exception:
            print(f"Discovery unavailable: {asset}", flush=True)

    return found


def spot(asset):
    pair = ASSETS[asset]

    try:
        result = request(
            f"https://api.coinbase.com/v2/prices/{pair}/spot"
        )
        return float(result["data"]["amount"])
    except Exception:
        return None


def momentum(asset, price):
    values = history[asset]
    values.append(price)

    if len(values) < 12:
        return "WAIT", 0

    prices = list(values)
    fast = statistics.mean(prices[-3:])
    slow = statistics.mean(prices[-12:])
    change = (fast - slow) / slow

    if change > MIN_MOVE:
        return "UP", change

    if change < -MIN_MOVE:
        return "DOWN", change

    return "WAIT", change


def seconds_left(market):
    try:
        close = datetime.fromisoformat(
            market["close_time"].replace("Z", "+00:00")
        )
        return (close - datetime.now(timezone.utc)).total_seconds()
    except Exception:
        return -1


def scan():
    global markets, last_discovery

    now = time.time()

    if now - last_discovery >= DISCOVERY_INTERVAL:
        markets = discover()
        last_discovery = now

    prices = {}

    for asset in ASSETS:
        price = spot(asset)
        if price is not None:
            prices[asset] = price

    signals = {
        asset: momentum(asset, price)
        for asset, price in prices.items()
    }

    for market in markets:
        asset = market["_asset"]
        ticker = market["ticker"]

        if asset not in signals:
            continue

        remaining = seconds_left(market)

        if remaining < 30 or remaining > 900:
            continue

        direction, strength = signals[asset]

        if direction == "WAIT":
            continue

        previous = directions.get(ticker)
        directions[ticker] = direction

        if previous is None:
            continue

        if previous == direction:
            continue

        if now - last_alert.get(ticker, 0) < COOLDOWN:
            continue

        try:
            fresh = request(
                f"{KALSHI}/markets/{ticker}"
            )["market"]
        except Exception:
            continue

        strike = fresh.get("floor_strike")

        message = (
            f"{VERSION}\n\n"
            f"FLIP DETECTED: {asset}\n"
            f"{previous} -> {direction}\n"
            f"Spot: {prices[asset]}\n"
            f"Strike: {strike}\n"
            f"Momentum: {strength * 100:.4f}%\n"
            f"Remaining: {int(remaining)}s\n"
            f"Market: {ticker}\n\n"
            "Experimental momentum signal.\n"
            "Entry value not verified.\n"
            "No automatic trades."
        )

        notify(message)
        last_alert[ticker] = now

    print(
        f"{VERSION} | "
        f"Markets: {len(markets)} | "
        f"Feeds: {len(prices)} | "
        f"Scanner online",
        flush=True
    )


if __name__ == "__main__":
    notify(
        f"{VERSION}\n"
        "Scanner started.\n"
        "Automatic reversal monitoring.\n"
        "Paper testing only."
    )

    while True:
        started = time.monotonic()

        try:
            scan()
        except Exception as error:
            print(type(error).__name__, flush=True)

        elapsed = time.monotonic() - started
        time.sleep(max(1, INTERVAL - elapsed))
