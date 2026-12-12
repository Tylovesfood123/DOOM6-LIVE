
# ==========================================================
# DOOM V12 - SCREENSHOT INTELLIGENCE & COMBO GUARDIAN
# SHADOW ONLY - PAPER ANALYSIS - NO AUTOMATED TRADING
# ==========================================================

import os
import re
import ast
import json
import math
import time
import tempfile
import threading
import subprocess
import urllib.request
import urllib.parse
import urllib.error

from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict, deque
from itertools import combinations

os.environ["DOOM_SHADOW_MODE"] = "1"

VERSION = "V12.0"

API = "https://external-api.kalshi.com/trade-api/v2"

TOKEN = os.getenv("DOOM_TEST_TELEGRAM_TOKEN", "")
OWNER = os.getenv("DOOM_TEST_CHAT_ID", "")

STATE_DIR = Path("/app/data/v12")
STATE_DIR.mkdir(parents=True, exist_ok=True)

STATE_FILE = STATE_DIR / "state.json"

MAX_IMAGES = 12
MAX_LEGS = 21
MAX_IMAGE_BYTES = 10_000_000
SESSION_TTL = 180
PRICE_TTL = 20
SCAN_INTERVAL = 10

LOCK = threading.RLock()

COOLDOWNS = {}
LAST_REQUEST = {}
HISTORY = defaultdict(lambda: deque(maxlen=240))
SESSIONS = {}
WATCH = {}
MARKET_CACHE = {}
MARKET_CACHE_TIME = 0

ASSETS = [
    "BTC", "ETH", "SOL", "XRP", "DOGE",
    "BNB", "NEAR", "ZEC", "HYPE", "ADA",
    "AVAX", "LTC", "TON", "GOLD", "SILVER",
    "COPPER", "PLATINUM", "PALLADIUM",
    "BRENT", "WTI", "NATGAS", "COFFEE",
    "AUDUSD", "EURUSD", "GBPUSD", "USDCAD",
    "USDJPY", "USDMXN", "USDCHF", "NZDUSD",
    "USDCNY", "USDCNH", "USDHKD", "USDSGD",
    "USDZAR", "USDTRY", "USDINR", "USDKRW",
    "USDPLN", "USDTHB"
]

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

TWELVE_KEY = os.getenv(
    "TWELVE_DATA_API_KEY",
    os.getenv("TWELVEDATA_API_KEY", "")
)

TWELVE_PAIRS = {
    "GOLD": "XAU/USD",
    "SILVER": "XAG/USD",
    "PLATINUM": "XPT/USD",
    "PALLADIUM": "XPD/USD"
}

for asset in ASSETS:
    if len(asset) == 6 and (
        asset.startswith("USD")
        or asset.endswith("USD")
    ):
        TWELVE_PAIRS[asset] = (
            asset[:3] + "/" + asset[3:]
        )


def log(event, **data):
    print(
        VERSION + " " + event + " " +
        json.dumps(data, default=str),
        flush=True
    )


def num(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except Exception:
        return None


def epoch(value):
    if isinstance(value, (float, int)):
        return float(value)

    try:
        return datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        ).timestamp()
    except Exception:
        return None


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state():
    with LOCK:
        state = {
            "watch": WATCH,
            "cooldowns": COOLDOWNS
        }

        temp = STATE_FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(state))
        os.replace(temp, STATE_FILE)


saved = load_state()
WATCH.update(saved.get("watch", {}))
COOLDOWNS.update(saved.get("cooldowns", {}))


# ==========================================================
# SAFE NETWORK REQUESTS
# ==========================================================

def request_json(url, provider, params=None,
                 timeout=8):

    if params:
        url += "?" + urllib.parse.urlencode(params)

    interval = {
        "kalshi": 1.2,
        "kraken": 1.0,
        "twelvedata": 8.0
    }.get(provider, 0)

    with LOCK:
        now = time.time()

        if now < COOLDOWNS.get(provider, 0):
            raise RuntimeError(
                provider + " cooldown"
            )

        delay = interval - (
            now - LAST_REQUEST.get(provider, 0)
        )

        if delay > 0:
            time.sleep(delay)

        LAST_REQUEST[provider] = time.time()

    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "User-Agent": "DOOM-V12-Shadow"
        }
    )

    try:
        with urllib.request.urlopen(
            request, timeout=timeout
        ) as response:
            return json.load(response)

    except urllib.error.HTTPError as exc:

        if exc.code == 429:
            delay = num(
                exc.headers.get("Retry-After")
            ) or 120

            COOLDOWNS[provider] = (
                time.time() + max(120, delay)
            )

            save_state()

        raise RuntimeError(
            provider + " HTTP " + str(exc.code)
        ) from None


def kalshi(path, params=None):

    if not path.startswith("/markets"):
        raise ValueError("Endpoint not permitted")

    return request_json(
        API + path, "kalshi", params
    )


# ==========================================================
# TELEGRAM TEST BOT
# ==========================================================

def telegram(method, payload=None):

    allowed = {
        "getUpdates",
        "getFile",
        "sendMessage",
        "getMe"
    }

    if method not in allowed:
        raise ValueError("Telegram method blocked")

    if not TOKEN:
        raise RuntimeError("Test token missing")

    url = (
        "https://api.telegram.org/bot"
        + TOKEN + "/" + method
    )

    request = urllib.request.Request(
        url,
        data=json.dumps(payload or {}).encode(),
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request, timeout=35
        ) as response:
            result = json.load(response)

        if not result.get("ok"):
            raise RuntimeError("Telegram API error")

        return result.get("result")

    except Exception:
        raise RuntimeError(
            "Telegram request unsuccessful"
        ) from None


def send(chat, message):

    if str(chat) != OWNER:
        return

    for start in range(0, len(message), 3500):
        telegram(
            "sendMessage",
            {
                "chat_id": chat,
                "text": message[start:start + 3500]
            }
        )


def download_image(file_id, path):

    result = telegram(
        "getFile", {"file_id": file_id}
    )

    if result.get("file_size", 0) > MAX_IMAGE_BYTES:
        raise ValueError("Image too large")

    file_path = result["file_path"]

    url = (
        "https://api.telegram.org/file/bot"
        + TOKEN + "/" + file_path
    )

    with urllib.request.urlopen(
        url, timeout=15
    ) as response:
        data = response.read(MAX_IMAGE_BYTES + 1)

    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image too large")

    Path(path).write_bytes(data)


# ==========================================================
# SCREENSHOT INTELLIGENCE
# ==========================================================

TARGET_PATTERN = re.compile(
    r"(?i)\b(?:target|price\s+to\s+beat)"
    r"\s*[:$ ]*\s*"
    r"(\d[\d,]*(?:\.\d+)?)"
)

ASSET_PATTERN = re.compile(
    r"\b(" +
    "|".join(sorted(ASSETS, key=len, reverse=True))
    + r")\s*15\s*min",
    re.I
)


def read_screenshot(path):

    targets = set()
    names = set()

    for mode in ("6", "11", "3"):

        try:
            result = subprocess.run(
                [
                    "tesseract",
                    str(path),
                    "stdout",
                    "--psm", mode
                ],
                capture_output=True,
                text=True,
                timeout=12,
                check=True
            )

            text = result.stdout

            for match in TARGET_PATTERN.finditer(text):
                value = num(
                    match.group(1).replace(",", "")
                )

                if value is not None and value > 0:
                    targets.add(value)

            for match in ASSET_PATTERN.finditer(text):
                names.add(match.group(1).upper())

        except Exception:
            continue

    return {
        "targets": sorted(targets),
        "assets": sorted(names)
    }


def add_image(chat, file_id):

    with tempfile.TemporaryDirectory() as directory:

        path = Path(directory) / "market.jpg"

        download_image(file_id, path)
        result = read_screenshot(path)

    now = time.time()

    session = SESSIONS.get(chat)

    if not session or now - session["time"] > SESSION_TTL:
        session = {
            "time": now,
            "targets": set(),
            "assets": set(),
            "images": 0
        }

    if session["images"] >= MAX_IMAGES:
        send(chat, "Image limit reached. Use /clear.")
        return

    session["images"] += 1
    session["time"] = now

    session["targets"].update(result["targets"])
    session["assets"].update(result["assets"])

    SESSIONS[chat] = session

    send(
        chat,
        "DOOM V12 | SCREENSHOT RECEIVED\n"
        f"Images: {session['images']}\n"
        f"Unique target readings: "
        f"{len(session['targets'])}\n"
        f"Visible asset names: "
        f"{', '.join(sorted(session['assets']))}\n\n"
        "Send additional screenshots or /analyze.\n"
        "Screenshot prices are not live quotes."
    )


# ==========================================================
# LIVE MARKET DIRECTORY
# ==========================================================

def asset_of(ticker):

    prefix = ticker.split("-")[0]

    for asset in ASSETS:
        if prefix == "KX" + asset + "15M":
            return asset

    return None


def active_market(market):

    close = epoch(market.get("close_time"))

    return (
        market.get("status") in ("active", "open")
        and close is not None
        and 0 < close - time.time() <= 900
    )


def directory():

    global MARKET_CACHE_TIME

    if time.time() - MARKET_CACHE_TIME < 15:
        return dict(MARKET_CACHE)

    found = {}
    cursor = None

    # Bounded directory search. Coverage is not
    # assumed complete if pagination remains.

    for _ in range(5):

        params = {
            "status": "open",
            "mve_filter": "exclude",
            "limit": 1000
        }

        if cursor:
            params["cursor"] = cursor

        data = kalshi("/markets", params)

        for market in data.get("markets", []):

            ticker = market.get("ticker", "")

            if asset_of(ticker) and active_market(market):
                found[ticker] = market

        cursor = data.get("cursor")

        if not cursor:
            break

    MARKET_CACHE.clear()
    MARKET_CACHE.update(found)
    MARKET_CACHE_TIME = time.time()

    log(
        "DIRECTORY",
        markets=len(found),
        pagination_incomplete=bool(cursor)
    )

    return found


def match_targets(session, markets):

    matched = {}

    for target in session["targets"]:

        candidates = []

        for ticker, market in markets.items():

            strike = num(market.get("floor_strike"))

            if strike is None or strike <= 0:
                continue

            if market.get("cap_strike") is not None:
                continue

            if abs(strike - target) <= max(
                1e-9, abs(strike) * 1e-8
            ):
                candidates.append(market)

        # Do not guess when two contracts share a strike.
        if len(candidates) == 1:

            market = candidates[0]

            matched[market["ticker"]] = market

    return matched


def get_market(ticker):

    safe = urllib.parse.quote(ticker, safe="")

    return kalshi(
        "/markets/" + safe
    ).get("market", {})


def batch_markets(tickers):

    if not tickers:
        return {}

    data = kalshi(
        "/markets",
        {
            "tickers": ",".join(tickers),
            "limit": 100
        }
    )

    requested = set(tickers)

    return {
        market["ticker"]: market
        for market in data.get("markets", [])
        if market.get("ticker") in requested
    }


def quote(market, side, kind):

    value = num(
        market.get(
            side + "_" + kind + "_dollars"
        )
    )

    if value is None:
        cents = num(
            market.get(side + "_" + kind)
        )

        if cents is not None:
            value = cents / 100

    if value is not None and 0 <= value <= 1:
        return value

    return None


def orderbook(ticker):

    safe = urllib.parse.quote(ticker, safe="")

    data = kalshi(
        "/markets/" + safe + "/orderbook"
    )

    fixed = data.get("orderbook_fp")

    if isinstance(fixed, dict):
        book = fixed
        suffix = "_dollars"
        divisor = 1
    else:
        book = data.get("orderbook", {})
        suffix = ""
        divisor = 100

    result = {}

    for side in ("yes", "no"):

        levels = []

        for level in book.get(side + suffix) or []:

            if not isinstance(level, (list, tuple)):
                continue

            if len(level) < 2:
                continue

            price = num(level[0])
            size = num(level[1])

            if price is None or size is None:
                continue

            price /= divisor

            if 0 < price <= 1 and size > 0:
                levels.append((price, size))

        result[side] = sorted(
            levels, reverse=True
        )

    return {
        "levels": result,
        "received_at": time.time(),
        "exchange_timestamp_verified": False
    }


# ==========================================================
# INDEPENDENT PRICE ENGINE
# ==========================================================

def add_price(asset, price, stamp, source):

    price = num(price)
    stamp = epoch(stamp)

    if price is None or price <= 0:
        return

    if stamp is None:
        return

    if not -5 <= time.time() - stamp <= PRICE_TTL:
        return

    history = HISTORY[asset]

    if history and stamp <= history[-1][0]:
        return

    history.append((stamp, price, source))


def fetch_price(asset):

    if asset in PAIRS:

        data = request_json(
            "https://api.kraken.com/0/public/Trades",
            "kraken",
            {"pair": PAIRS[asset], "count": 10}
        )

        if data.get("error"):
            return

        for key, trades in data.get("result", {}).items():

            if key == "last":
                continue

            for trade in trades:

                if len(trade) >= 3:
                    add_price(
                        asset,
                        trade[0],
                        num(trade[2]),
                        "Kraken"
                    )

    elif asset in TWELVE_PAIRS and TWELVE_KEY:

        data = request_json(
            "https://api.twelvedata.com/quote",
            "twelvedata",
            {
                "symbol": TWELVE_PAIRS[asset],
                "apikey": TWELVE_KEY
            }
        )

        if str(data.get("code")) == "429":
            COOLDOWNS["twelvedata"] = (
                time.time() + 300
            )
            save_state()
            return

        add_price(
            asset,
            data.get("close"),
            num(data.get("timestamp")),
            "Twelve Data"
        )


def latest(asset):

    history = HISTORY[asset]

    if not history:
        return None

    stamp, price, source = history[-1]

    if not -5 <= time.time() - stamp <= PRICE_TTL:
        return None

    return stamp, price, source


def momentum(asset, seconds):

    current = latest(asset)

    if not current:
        return None

    stamp, price, _ = current

    target = stamp - seconds

    earlier = min(
        HISTORY[asset],
        key=lambda row: abs(row[0] - target)
    )

    if abs(earlier[0] - target) > max(
        10, seconds * 0.20
    ):
        return None

    return price / earlier[1] - 1


# ==========================================================
# UP/DOWN AND REVERSAL ANALYSIS
# ==========================================================

def analyze_market(market):

    ticker = market["ticker"]
    asset = asset_of(ticker)

    strike = num(market.get("floor_strike"))

    current = latest(asset)

    if not active_market(market):
        return None

    if strike is None or strike <= 0:
        return None

    if market.get("cap_strike") is not None:
        return None

    if not current:
        return None

    stamp, price, source = current

    distance = price / strike - 1

    m1 = momentum(asset, 60)
    m3 = momentum(asset, 180)

    rows = []

    for side in ("yes", "no"):

        sign = 1 if side == "yes" else -1

        bid = quote(market, side, "bid")
        ask = quote(market, side, "ask")

        signed_distance = sign * distance

        reversal = "INSUFFICIENT HISTORY"

        if m1 is not None and m3 is not None:

            if sign * m1 < 0 < sign * m3:
                reversal = "ADVERSE MOMENTUM REVERSAL"

            elif sign * m3 < 0 < sign * m1:
                reversal = "FAVORABLE MOMENTUM REVERSAL"

            elif sign * m1 > 0 and sign * m3 > 0:
                reversal = "ALIGNED MOMENTUM"

            else:
                reversal = "MIXED OR ADVERSE"

        # Evidence ranking, not probability.
        # Never convert this score into win odds.

        score = 0

        if signed_distance > 0:
            score += 1

        if m1 is not None and sign * m1 > 0:
            score += 1

        if m3 is not None and sign * m3 > 0:
            score += 1

        if reversal == "ADVERSE MOMENTUM REVERSAL":
            score -= 2

        rows.append({
            "ticker": ticker,
            "asset": asset,
            "side": side,
            "strike": strike,
            "price": price,
            "source": source,
            "source_time": stamp,
            "distance_pct": signed_distance * 100,
            "momentum_1m": m1,
            "momentum_3m": m3,
            "reversal": reversal,
            "bid": bid,
            "ask": ask,
            "evidence_score": score,
            "probability": None,
            "edge_after_fees": None,
            "close_time": market.get("close_time")
        })

    return rows


# ==========================================================
# COMBO EVALUATION
# ==========================================================

def group(asset):

    if asset in PAIRS or asset == "BNB":
        return "CRYPTO"

    if asset in (
        "GOLD", "SILVER", "COPPER",
        "PLATINUM", "PALLADIUM"
    ):
        return "METALS"

    if asset in ("BRENT", "WTI", "NATGAS"):
        return "ENERGY"

    if asset in TWELVE_PAIRS:
        return "FX"

    return "OTHER"


def combo_diagnostics(rows):

    groups = defaultdict(int)

    for row in rows:
        groups[group(row["asset"])] += 1

    return {
        "legs": len(rows),
        "groups": dict(groups),
        "largest_group": max(groups.values()),
        "weakest_score": min(
            row["evidence_score"] for row in rows
        ),
        "joint_probability": None,
        "combined_quote": None,
        "fee_adjusted_edge": None,
        "qualified": False
    }


def evaluate_combos(rows, size):

    # Paper candidates only.
    # No independence assumption or invented
    # correlation-adjusted probability.

    best_by_ticker = {}

    for row in rows:

        if row["evidence_score"] < 3:
            continue

        if row["reversal"] != "ALIGNED MOMENTUM":
            continue

        if row["ask"] is None:
            continue

        old = best_by_ticker.get(row["ticker"])

        if old is None or (
            row["evidence_score"] > old["evidence_score"]
        ):
            best_by_ticker[row["ticker"]] = row

    candidates = sorted(
        best_by_ticker.values(),
        key=lambda row: (
            row["evidence_score"],
            row["distance_pct"]
        ),
        reverse=True
    )

    # Group by exact expiry.
    by_expiry = defaultdict(list)

    for row in candidates:
        by_expiry[row["close_time"]].append(row)

    reports = []

    for expiry, available in by_expiry.items():

        if len(available) < size:
            continue

        # Bounded candidate generation.
        # Avoid exhaustive combinatorial search.

        pools = []

        pools.append(available[:size])

        diversified = []
        used = defaultdict(int)

        remaining = list(available)

        while remaining and len(diversified) < size:

            remaining.sort(
                key=lambda row: (
                    used[group(row["asset"])],
                    -row["evidence_score"],
                    -row["distance_pct"]
                )
            )

            row = remaining.pop(0)

            diversified.append(row)
            used[group(row["asset"])] += 1

        pools.append(diversified)

        seen = set()

        for pool in pools:

            key = tuple(sorted(
                row["ticker"] for row in pool
            ))

            if key in seen:
                continue

            seen.add(key)

            reports.append({
                "expiry": expiry,
                "rows": pool,
                "diagnostics": combo_diagnostics(pool)
            })

    return reports


# ==========================================================
# SCREENSHOT ANALYSIS COMMAND
# ==========================================================

def analyze_session(chat, size):

    session = SESSIONS.get(chat)

    if not session:
        send(chat, "Send market screenshots first.")
        return

    if time.time() - session["time"] > SESSION_TTL:
        send(chat, "Screenshots expired. Send new images.")
        return

    send(chat, "DOOM V12 | Verifying live markets...")

    markets = directory()

    matched = match_targets(session, markets)

    if not matched:
        send(
            chat,
            "NO VERIFIED CONTRACT MATCHES\n"
            "Directory coverage or OCR may be incomplete."
        )
        return

    fresh = batch_markets(list(matched))

    # Bounded independent requests.
    # Do not claim full coverage.

    assets = sorted({
        asset_of(ticker)
        for ticker in fresh
        if asset_of(ticker)
    })

    for asset in assets[:6]:

        try:
            fetch_price(asset)

        except Exception as exc:
            log(
                "PRICE GAP",
                asset=asset,
                error=str(exc)
            )

    rows = []

    for market in fresh.values():

        result = analyze_market(market)

        if result:
            rows.extend(result)

    lines = [
        "DOOM V12 | MARKET INTELLIGENCE",
        "SHADOW PAPER ANALYSIS",
        "",
        f"Images: {session['images']}",
        f"Matched contracts: {len(matched)}",
        f"Returned live markets: {len(fresh)}",
        f"Independent coverage: {len(rows)//2}",
        ""
    ]

    for row in sorted(
        rows,
        key=lambda r: r["evidence_score"],
        reverse=True
    ):

        direction = (
            "UP" if row["side"] == "yes"
            else "DOWN"
        )

        lines.append(
            f"{row['asset']} {direction} | "
            f"distance {row['distance_pct']:+.4f}%"
        )

        lines.append(
            f"Reference: {row['price']} | "
            f"Strike: {row['strike']}"
        )

        lines.append(
            f"Market ask snapshot: {row['ask']}"
        )

        lines.append(
            f"Signal: {row['reversal']}"
        )

        lines.append("")

    reports = evaluate_combos(rows, size)

    lines.append(
        f"REQUESTED COMBO SIZE: {size}"
    )

    if not reports:

        lines.append(
            "NO QUALIFIED COMBO"
        )

        lines.append(
            "Insufficient aligned, fresh evidence."
        )

    else:

        for index, report in enumerate(reports[:2], 1):

            lines.append(
                f"PAPER CANDIDATE {index}"
            )

            for row in report["rows"]:

                side = (
                    "UP" if row["side"] == "yes"
                    else "DOWN"
                )

                lines.append(
                    f"{row['asset']} {side}"
                )

            lines.append(
                "Concentration: " +
                str(report["diagnostics"]["groups"])
            )

        lines.append(
            "NO VERIFIED POSITIVE-EDGE COMBO"
        )

    lines.extend([
        "",
        "Quote timestamp: unverified",
        "Joint probability: not estimated",
        "Combined entry and fees: unverified",
        "No automated trades."
    ])

    send(chat, "\n".join(lines))


# ==========================================================
# ACTIVE COMBO GUARDIAN
# ==========================================================

def register_watch(chat, ticker):

    market = get_market(ticker)

    if not active_market(market):
        send(chat, "Combo inactive or unavailable.")
        return

    legs = []

    for leg in market.get("mve_selected_legs", []):

        market_ticker = leg.get("market_ticker")
        side = leg.get("side")

        if not market_ticker:
            continue

        if side not in ("yes", "no"):
            continue

        legs.append({
            "ticker": market_ticker,
            "side": side
        })

    if not 2 <= len(legs) <= MAX_LEGS:
        send(chat, "Unsupported combo leg count.")
        return

    if len({leg["ticker"] for leg in legs}) != len(legs):
        send(chat, "Duplicate or conflicting legs.")
        return

    WATCH[str(chat)] = {
        "ticker": ticker,
        "legs": legs,
        "close_time": market["close_time"],
        "previous": {},
        "last_alert": 0,
        "cursor": 0
    }

    save_state()

    send(
        chat,
        "GUARDIAN REGISTERED\n"
        f"Legs: {len(legs)}\n"
        f"Expiry: {market['close_time']}\n"
        "Shadow monitoring only."
    )


def guardian_scan(chat, watch):

    close = epoch(watch.get("close_time"))

    if close is None or close <= time.time():

        WATCH.pop(str(chat), None)
        save_state()

        send(
            chat,
            "GUARDIAN | Contract window ended.\n"
            "Final settlement not yet verified."
        )
        return

    tickers = [
        leg["ticker"] for leg in watch["legs"]
    ]

    markets = batch_markets(tickers)

    assets = sorted({
        asset_of(ticker)
        for ticker in tickers
        if asset_of(ticker)
    })

    if assets:

        cursor = watch.get("cursor", 0)

        count = min(4, len(assets))

        for index in range(count):

            asset = assets[
                (cursor + index) % len(assets)
            ]

            try:
                fetch_price(asset)
            except Exception:
                pass

        watch["cursor"] = (
            cursor + count
        ) % len(assets)

    risks = []
    unknown = []
    crossings = []
    settled_losses = []

    for leg in watch["legs"]:

        market = markets.get(leg["ticker"])

        if not market:
            unknown.append(leg["ticker"])
            continue

        result = market.get("result")

        if result in ("yes", "no"):

            if result != leg["side"]:
                settled_losses.append(leg["ticker"])

            continue

        analysis = analyze_market(market)

        if not analysis:
            unknown.append(leg["ticker"])
            continue

        row = next(
            r for r in analysis
            if r["side"] == leg["side"]
        )

        previous = watch["previous"].get(
            leg["ticker"]
        )

        if previous:

            elapsed = (
                row["source_time"]
                - previous["source_time"]
            )

            if (
                0 < elapsed <= 60
                and previous["distance_pct"] > 0
                and row["distance_pct"] < 0
            ):
                crossings.append(row["asset"])

        watch["previous"][leg["ticker"]] = {
            "distance_pct": row["distance_pct"],
            "source_time": row["source_time"]
        }

        risks.append(row)

    # Remove reference observations that became
    # stale while the scan was running.

    current_risks = []

    for row in risks:

        if time.time() - row["source_time"] <= PRICE_TTL:
            current_risks.append(row)
        else:
            unknown.append(row["ticker"])

    risks = sorted(
        current_risks,
        key=lambda row: row["distance_pct"]
    )

    book = None

    try:
        book = orderbook(watch["ticker"])
    except Exception as exc:
        log("COMBO BOOK GAP", error=str(exc))

    best_bid = None
    bid_quantity = 0

    if book and book["levels"]["yes"]:
        best_bid, bid_quantity = book["levels"]["yes"][0]

    adverse = [
        row for row in risks
        if row["distance_pct"] < 0
    ]

    coverage = len(risks)

    log(
        "GUARDIAN SUMMARY",
        ticker=watch["ticker"],
        legs=len(tickers),
        reference_coverage=coverage,
        unknown=unknown,
        adverse_crossings=crossings,
        settled_losses=settled_losses,
        best_combo_bid=best_bid,
        best_bid_quantity=bid_quantity,
        cashout_verified=False
    )

    if time.time() - watch["last_alert"] >= 30:

        lines = [
            "DOOM V12 | ACTIVE GUARDIAN",
            f"Fresh reference legs: "
            f"{coverage}/{len(tickers)}",
            f"Unknown legs: {len(set(unknown))}",
            ""
        ]

        if settled_losses:
            lines.append("SETTLED ADVERSE LEG DETECTED")

        elif crossings:
            lines.append(
                "CAUTION | ADVERSE STRIKE CROSS"
            )

        elif adverse:
            lines.append(
                "CAUTION | ADVERSE REFERENCE PRICE"
            )

        else:
            lines.append(
                "OBSERVATION | NO CONFIRMED CROSS"
            )

        for row in risks[:5]:

            lines.append(
                f"{row['asset']} "
                f"{row['side'].upper()} "
                f"{row['distance_pct']:+.4f}%"
            )

        lines.extend([
            "",
            f"Combo bid snapshot: {best_bid}",
            f"Bid quantity: {bid_quantity}",
            "Executable cashout: unverified",
            "HOLD/EXIT decision: not generated",
            "No automated trades."
        ])

        send(chat, "\n".join(lines))

        watch["last_alert"] = time.time()

    save_state()


# ==========================================================
# BACKGROUND MONITOR
# ==========================================================

def guardian_worker():

    while True:

        for chat, watch in list(WATCH.items()):

            try:
                guardian_scan(chat, watch)

            except Exception as exc:
                log(
                    "GUARDIAN ERROR",
                    error=str(exc)
                )

        time.sleep(SCAN_INTERVAL)


# ==========================================================
# TELEGRAM COMMANDS
# ==========================================================

def handle(message):

    chat = str(
        message.get("chat", {}).get("id", "")
    )

    if chat != OWNER:
        return

    photos = message.get("photo", [])

    if photos:

        add_image(
            chat,
            photos[-1]["file_id"]
        )

        return

    document = message.get("document", {})

    if document.get("mime_type", "").startswith("image/"):

        add_image(
            chat,
            document["file_id"]
        )

        return

    text = message.get("text", "").strip()

    if not text:
        return

    parts = text.split()
    command = parts[0].split("@")[0].lower()

    if command in ("/start", "/help"):

        send(
            chat,
            "DOOM V12 | SHADOW INTELLIGENCE\n\n"
            "Send one or more screenshots.\n"
            "/analyze - Analyze all recognized markets\n"
            "/combo 2 - Evaluate two-leg candidates\n"
            "/combo 5 - Evaluate five-leg candidates\n"
            "/combo 17 - Evaluate seventeen legs\n"
            "/combo 21 - Evaluate twenty-one legs\n"
            "/watch TICKER - Register public combo\n"
            "/positions - Show watched combo\n"
            "/stopwatch - Stop monitoring\n"
            "/clear - Clear screenshot session\n"
            "/status - System status\n\n"
            "Paper analysis only. No trades."
        )

    elif command == "/status":

        send(
            chat,
            "DOOM V12 ONLINE\n"
            "Mode: SHADOW ONLY\n"
            "Screenshot recognition: enabled\n"
            "Independent price feeds: enabled\n"
            "Automated trading: disabled\n"
            f"Watched combos: {len(WATCH)}\n"
            f"Twelve Data configured: "
            f"{bool(TWELVE_KEY)}"
        )

    elif command == "/clear":

        SESSIONS.pop(chat, None)
        send(chat, "Screenshot session cleared.")

    elif command in ("/analyze", "/combo"):

        size = 2

        if len(parts) > 1:

            try:
                size = int(parts[1])
            except ValueError:
                send(chat, "Use /combo 2 through 21.")
                return

        if not 2 <= size <= MAX_LEGS:
            send(chat, "Combo size must be 2–21.")
            return

        analyze_session(chat, size)

    elif command == "/watch":

        if len(parts) != 2:
            send(chat, "Use /watch COMBO_TICKER")
            return

        ticker = parts[1].upper()

        if not re.fullmatch(
            r"[A-Z0-9-]{5,250}", ticker
        ):
            send(chat, "Invalid ticker.")
            return

        register_watch(chat, ticker)

    elif command == "/positions":

        watch = WATCH.get(chat)

        if watch:
            send(
                chat,
                "WATCHED COMBO\n"
                f"{watch['ticker']}\n"
                f"Legs: {len(watch['legs'])}\n"
                f"Expiry: {watch['close_time']}"
            )
        else:
            send(chat, "No registered combo.")

    elif command == "/stopwatch":

        WATCH.pop(chat, None)
        save_state()
        send(chat, "Guardian monitoring stopped.")

    else:

        send(chat, "Use /help for V12 commands.")


# ==========================================================
# STARTUP
# ==========================================================

def main():

    log(
        "STARTUP",
        shadow=True,
        trading=False,
        test_telegram_configured=bool(TOKEN),
        owner_configured=bool(OWNER),
        max_legs=MAX_LEGS
    )

    if not TOKEN or not OWNER:

        log(
            "WAITING FOR TEST TELEGRAM CONFIGURATION"
        )

        while True:
            time.sleep(60)

    # Never fall back to the production bot token.

    production_token = os.getenv(
        "TELEGRAM_BOT_TOKEN", ""
    )

    if production_token and TOKEN == production_token:

        raise RuntimeError(
            "Test token matches production token"
        )

    telegram("getMe")

    thread = threading.Thread(
        target=guardian_worker,
        daemon=True
    )

    thread.start()

    offset = 0

    log("TEST TELEGRAM ONLINE")

    while True:

        try:

            updates = telegram(
                "getUpdates",
                {
                    "offset": offset,
                    "timeout": 20,
                    "allowed_updates": ["message"]
                }
            )

            for update in updates or []:

                offset = max(
                    offset,
                    update["update_id"] + 1
                )

                try:
                    handle(update.get("message", {}))

                except Exception as exc:

                    log(
                        "MESSAGE ERROR",
                        error=str(exc)
                    )

                    chat = str(
                        update.get("message", {})
                        .get("chat", {})
                        .get("id", "")
                    )

                    if chat == OWNER:
                        send(
                            chat,
                            "Analysis incomplete. "
                            "Check fresh screenshots "
                            "and try again."
                        )

        except Exception:

            log("TELEGRAM POLLING ERROR")
            time.sleep(5)


if __name__ == "__main__":
    main()
