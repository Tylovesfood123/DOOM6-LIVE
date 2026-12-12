
# ==================================================
# DOOM V11.2 - ACTIVE MARKET GUARDIAN
# SHADOW ONLY | READ ONLY | NO TRADING
# ==================================================

import os
import json
import time
import math
import hashlib
import urllib.request
import urllib.parse

from collections import deque
from concurrent.futures import ThreadPoolExecutor

os.environ["DOOM_SHADOW_MODE"] = "1"

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "8094dae17564dee8a799fb17e903e57977ed3ad3"

# Load pinned V11.1 without starting its main loop.

with urllib.request.urlopen(
    BASE + PIN + "/doom.py",
    timeout=30
) as response:
    source = response.read().decode("utf-8")

engine = {
    "__name__": "doom_guardian_base",
    "__file__": __file__
}

exec(
    compile(source, "guardian_v111.py", "exec"),
    engine
)

engine["VERSION"] = "V11.2"
engine["INTERVAL"] = 10
engine["REQUEST_BUDGET"] = 4

log = engine["log"]
number = engine["number"]
timestamp = engine["timestamp"]
quote = engine["quote"]
asset_name = engine["asset_name"]
STATE = engine["STATE"]

PRICE_HISTORY = {}
BOOK_HISTORY = {}
PRICE_CACHE = {}

PRICE_TTL = 20
HISTORY_LIMIT = 120
MIN_MOMENTUM = 0.0002

TWELVE_KEY = os.getenv(
    "TWELVE_DATA_API_KEY",
    os.getenv("TWELVEDATA_API_KEY", "")
)

CRYPTO_PAIRS = {
    "BTC": "XBTUSD",
    "ETH": "ETHUSD",
    "SOL": "SOLUSD",
    "XRP": "XRPUSD",
    "DOGE": "DOGEUSD",
    "ZEC": "ZECUSD",
    "NEAR": "NEARUSD",
    "ADA": "ADAUSD",
    "AVAX": "AVAXUSD",
    "LTC": "LTCUSD",
    "TON": "TONUSD",
    "HYPE": "HYPEUSD"
}

FX_PAIRS = {
    "AUDUSD": "AUD/USD",
    "EURUSD": "EUR/USD",
    "GBPUSD": "GBP/USD",
    "USDCAD": "USD/CAD",
    "USDJPY": "USD/JPY",
    "USDMXN": "USD/MXN",
    "USDCHF": "USD/CHF",
    "NZDUSD": "NZD/USD",
    "USDCNY": "USD/CNY",
    "USDHKD": "USD/HKD",
    "USDSGD": "USD/SGD",
    "USDZAR": "USD/ZAR",
    "USDTRY": "USD/TRY",
    "USDINR": "USD/INR",
    "USDKRW": "USD/KRW",
    "USDPLN": "USD/PLN",
    "USDTHB": "USD/THB"
}

COMMODITY_PAIRS = {
    "GOLD": "XAU/USD",
    "SILVER": "XAG/USD",
    "PLATINUM": "XPT/USD",
    "PALLADIUM": "XPD/USD"
}

# Provider symbols and settlement sources must be
# validated before expanding commodity coverage.

PROVIDER_COOLDOWNS = {}

# ==================================================
# INDEPENDENT PRICE FEEDS
# ==================================================

def public_json(url, provider):

    now = time.time()

    if now < PROVIDER_COOLDOWNS.get(provider, 0):
        raise RuntimeError("Provider cooldown")

    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "User-Agent": "DOOM-V11.2-Guardian"
        }
    )

    try:
        with urllib.request.urlopen(
            request, timeout=5
        ) as response:
            data = json.load(response)

    except urllib.error.HTTPError as exc:

        if exc.code == 429:

            retry = number(
                exc.headers.get("Retry-After")
            )

            delay = max(120, retry or 120)

            PROVIDER_COOLDOWNS[provider] = (
                time.time() + delay
            )

        # Do not log URLs containing API keys.
        raise RuntimeError(
            provider + " HTTP " + str(exc.code)
        ) from None

    return data


def save_price(asset, price, source, source_time):

    price = number(price)
    source_time = number(source_time)

    if price is None or price <= 0:
        return

    now = time.time()

    if source_time is None:
        return

    if not -5 <= now - source_time <= PRICE_TTL:
        return

    history = PRICE_HISTORY.setdefault(
        asset,
        deque(maxlen=HISTORY_LIMIT)
    )

    if history and source_time <= history[-1][0]:
        return

    history.append((source_time, price))

    PRICE_CACHE[asset] = {
        "price": price,
        "source": source,
        "source_time": source_time,
        "received_at": now
    }


def fetch_kraken(asset):

    pair = CRYPTO_PAIRS.get(asset)

    if not pair:
        return

    url = (
        "https://api.kraken.com/0/public/Trades?"
        + urllib.parse.urlencode({
            "pair": pair,
            "count": 10
        })
    )

    data = public_json(url, "kraken")

    if data.get("error"):
        raise RuntimeError("Kraken pair unavailable")

    result = data.get("result", {})

    for key, trades in result.items():

        if key == "last":
            continue

        if not isinstance(trades, list):
            continue

        valid = []

        for trade in trades:

            if not isinstance(trade, list):
                continue

            if len(trade) < 3:
                continue

            price = number(trade[0])
            trade_time = number(trade[2])

            if price is not None and trade_time is not None:
                valid.append((trade_time, price))

        if valid:

            trade_time, price = max(valid)

            save_price(
                asset,
                price,
                "Kraken public trades",
                trade_time
            )


def fetch_twelve(asset):

    if not TWELVE_KEY:
        return

    symbol = FX_PAIRS.get(asset)

    if not symbol:
        symbol = COMMODITY_PAIRS.get(asset)

    if not symbol:
        return

    url = (
        "https://api.twelvedata.com/quote?"
        + urllib.parse.urlencode({
            "symbol": symbol,
            "apikey": TWELVE_KEY
        })
    )

    data = public_json(url, "twelvedata")

    if data.get("status") == "error":

        if str(data.get("code")) == "429":

            PROVIDER_COOLDOWNS["twelvedata"] = (
                time.time() + 300
            )

        raise RuntimeError(
            "Twelve Data quote unavailable"
        )

    save_price(
        asset,
        data.get("close"),
        "Twelve Data quote",
        data.get("timestamp")
    )


def refresh_prices(assets):

    crypto = sorted(
        asset for asset in assets
        if asset in CRYPTO_PAIRS
    )

    other = sorted(
        asset for asset in assets
        if asset in FX_PAIRS
        or asset in COMMODITY_PAIRS
    )

    # Conservative rotating request budget.
    # No unsupported assets receive invented prices.

    cursor = int(
        STATE.get("v112_crypto_cursor", 0)
    )

    selected = []

    if crypto:

        count = min(3, len(crypto))

        selected = [
            crypto[(cursor + i) % len(crypto)]
            for i in range(count)
        ]

        STATE["v112_crypto_cursor"] = (
            cursor + count
        ) % len(crypto)

    if selected:

        with ThreadPoolExecutor(
            max_workers=2
        ) as pool:

            futures = {
                asset: pool.submit(
                    fetch_kraken, asset
                )
                for asset in selected
            }

            for asset, future in futures.items():

                try:
                    future.result()

                except Exception:

                    log(
                        "PRICE UNAVAILABLE",
                        asset=asset,
                        provider="kraken"
                    )

    if other and TWELVE_KEY:

        now = time.time()

        # At most one Twelve Data request
        # per 30 seconds.

        if now >= STATE.get(
            "v112_next_twelve", 0
        ):

            STATE["v112_next_twelve"] = now + 30

            cursor = int(
                STATE.get("v112_fx_cursor", 0)
            )

            asset = other[cursor % len(other)]

            STATE["v112_fx_cursor"] = cursor + 1

            try:
                fetch_twelve(asset)

            except Exception:

                log(
                    "PRICE UNAVAILABLE",
                    asset=asset,
                    provider="twelvedata"
                )


def fresh_price(asset):

    record = PRICE_CACHE.get(asset)

    if not record:
        return None

    age = time.time() - record["source_time"]

    if not -5 <= age <= PRICE_TTL:
        return None

    return record


# ==================================================
# MOMENTUM AND STRIKE DISTANCE
# ==================================================

def momentum(asset, seconds):

    history = PRICE_HISTORY.get(asset)

    if not history or len(history) < 2:
        return None

    latest_time, latest_price = history[-1]

    if time.time() - latest_time > PRICE_TTL:
        return None

    target = latest_time - seconds

    earlier = min(
        history,
        key=lambda item: abs(item[0] - target)
    )

    tolerance = max(10, seconds * 0.20)

    if abs(earlier[0] - target) > tolerance:
        return None

    if earlier[1] <= 0:
        return None

    return latest_price / earlier[1] - 1


def enrich_leg(record):

    asset = record.get("asset")
    side = record.get("side")

    record["underlying_status"] = "UNAVAILABLE"
    record["reversal"] = "NOT ESTIMATED"
    record["signed_strike_distance_pct"] = None

    price_record = fresh_price(asset)

    if not price_record:
        return record

    price = price_record["price"]

    record["underlying_status"] = "REFERENCE ONLY"
    record["underlying_price"] = price
    record["underlying_source"] = price_record["source"]

    record["underlying_age_seconds"] = round(
        time.time() - price_record["source_time"],
        2
    )

    m1 = momentum(asset, 60)
    m3 = momentum(asset, 180)

    record["momentum_1m_pct"] = (
        m1 * 100 if m1 is not None else None
    )

    record["momentum_3m_pct"] = (
        m3 * 100 if m3 is not None else None
    )

    floor = number(record.get("floor_strike"))
    cap = number(record.get("cap_strike"))

    # Only evaluate recognized single-threshold
    # 15-minute contracts. Reference prices are
    # not guaranteed to match settlement prices.

    if (
        asset is None
        or floor is None
        or floor <= 0
        or cap is not None
        or side not in ("yes", "no")
    ):
        return record

    direction = 1 if side == "yes" else -1

    distance = direction * (
        (price - floor) / floor
    )

    record["signed_strike_distance_pct"] = (
        distance * 100
    )

    record["reference_strike_state"] = (
        "FAVORABLE" if distance > 0
        else "ADVERSE" if distance < 0
        else "AT STRIKE"
    )

    previous = STATE.get(
        "v112_reference_states", {}
    ).get(record["ticker"])

    source_time = price_record["source_time"]

    if previous:

        previous_time = previous.get(
            "source_time", 0
        )

        previous_distance = number(
            previous.get("distance")
        )

        if (
            previous_distance is not None
            and 0 < source_time - previous_time <= 60
            and previous.get("side") == side
        ):

            if previous_distance > 0 and distance < 0:

                record["reversal"] = (
                    "ADVERSE REFERENCE STRIKE CROSS"
                )

            elif previous_distance < 0 and distance > 0:

                record["reversal"] = (
                    "FAVORABLE REFERENCE STRIKE CROSS"
                )

    if m1 is not None and m3 is not None:

        short = direction * m1
        longer = direction * m3

        if (
            short < -MIN_MOMENTUM
            and longer > MIN_MOMENTUM
        ):

            record["momentum_signal"] = (
                "POTENTIAL ADVERSE REVERSAL"
            )

        elif (
            short > MIN_MOMENTUM
            and longer < -MIN_MOMENTUM
        ):

            record["momentum_signal"] = (
                "POTENTIAL FAVORABLE REVERSAL"
            )

        elif short < 0 and longer < 0:

            record["momentum_signal"] = (
                "ADVERSE MOMENTUM"
            )

        elif short > 0 and longer > 0:

            record["momentum_signal"] = (
                "FAVORABLE MOMENTUM"
            )

        else:

            record["momentum_signal"] = "MIXED"

    STATE.setdefault(
        "v112_reference_states", {}
    )[record["ticker"]] = {
        "distance": distance,
        "source_time": source_time,
        "side": side
    }

    return record


# ==================================================
# SEPARATE COMBO ORDER BOOK
# ==================================================

def parse_book_levels(levels, dollars):

    output = []

    if not isinstance(levels, list):
        return output

    for level in levels:

        if not isinstance(level, (list, tuple)):
            continue

        if len(level) < 2:
            continue

        price = number(level[0])
        quantity = number(level[1])

        if price is None or quantity is None:
            continue

        if not dollars:
            price /= 100

        if 0 < price <= 1 and quantity > 0:
            output.append((price, quantity))

    return sorted(output, reverse=True)


def combo_orderbook(ticker):

    if not engine["valid_ticker"](ticker):
        raise ValueError("Invalid combo ticker")

    path = (
        "/markets/"
        + urllib.parse.quote(ticker, safe="")
        + "/orderbook"
    )

    data = engine["api_get"](path)

    fixed = data.get("orderbook_fp")

    if isinstance(fixed, dict):

        yes = parse_book_levels(
            fixed.get("yes_dollars"), True
        )

        no = parse_book_levels(
            fixed.get("no_dollars"), True
        )

    else:

        book = data.get("orderbook")

        if not isinstance(book, dict):
            raise ValueError("Order book unavailable")

        yes = parse_book_levels(
            book.get("yes"), False
        )

        no = parse_book_levels(
            book.get("no"), False
        )

    best_yes = yes[0] if yes else None
    best_no = no[0] if no else None

    fingerprint = hashlib.sha256(
        json.dumps([yes, no]).encode()
    ).hexdigest()

    previous = BOOK_HISTORY.get(ticker)

    changed = (
        previous is not None
        and previous != fingerprint
    )

    BOOK_HISTORY[ticker] = fingerprint

    return {
        "received_at": time.time(),
        "best_yes_bid": (
            best_yes[0] if best_yes else None
        ),
        "best_yes_bid_quantity": (
            best_yes[1] if best_yes else 0
        ),
        "implied_yes_ask": (
            round(1 - best_no[0], 6)
            if best_no else None
        ),
        "yes_bid_levels": len(yes),
        "total_yes_bid_quantity": sum(
            quantity for price, quantity in yes
        ),
        "book_changed_since_previous": changed,
        "exchange_quote_timestamp": None,
        "freshness": "RETRIEVED NOT TIME VERIFIED",
        "cashout": "NOT VERIFIED"
    }


# ==================================================
# QUOTE FRESHNESS
# ==================================================

original_observe = engine["observe_leg"]


def observe_leg(leg, market, observed_at):

    record = original_observe(
        leg, market, observed_at
    )

    previous = STATE.get(
        "observations", {}
    ).get(leg["ticker"], {})

    old_bid = number(previous.get("bid"))
    old_ask = number(previous.get("ask"))

    bid = number(record.get("bid"))
    ask = number(record.get("ask"))

    changed = (
        old_bid is not None
        and old_ask is not None
        and bid is not None
        and ask is not None
        and (bid != old_bid or ask != old_ask)
    )

    record["snapshot_changed"] = changed

    record["snapshot_received_at"] = observed_at

    # Market updated_time is not necessarily a
    # quote-specific timestamp. Never promote a
    # stale snapshot to verified simply because
    # the HTTP request succeeded.

    record["quote_timestamp_verified"] = False

    record["quote_freshness_evidence"] = (
        "SNAPSHOT CHANGE OBSERVED"
        if changed
        else "NO QUOTE SPECIFIC TIMESTAMP"
    )

    return enrich_leg(record)


engine["observe_leg"] = observe_leg


# ==================================================
# ACTIVE COMBO MONITOR
# ==================================================

def scan_combo():

    combo = STATE["combo"]
    legs = combo["legs"]

    assets = {
        asset_name(leg["ticker"])
        for leg in legs
    }

    assets.discard(None)

    # Retrieve all individual markets together.

    tickers = [
        leg["ticker"] for leg in legs
    ]

    markets = engine["batch_markets"](tickers)

    observed_at = time.time()

    combo_market = {}
    book = {}

    # Separate multivariate contract request.

    try:

        combo_market = engine["get_market"](
            combo["ticker"]
        )

        log(
            "COMBO MARKET",
            ticker=combo["ticker"],
            status=combo_market.get("status"),
            yes_bid=quote(
                combo_market, "yes", "bid"
            ),
            yes_ask=quote(
                combo_market, "yes", "ask"
            ),
            updated_time=combo_market.get(
                "updated_time"
            )
        )

    except Exception as exc:

        log(
            "COMBO MARKET UNAVAILABLE",
            error=str(exc)
        )

    # Separate order book request.

    try:

        book = combo_orderbook(
            combo["ticker"]
        )

        log(
            "COMBO ORDERBOOK",
            ticker=combo["ticker"],
            **book
        )

    except Exception as exc:

        log(
            "COMBO ORDERBOOK UNAVAILABLE",
            error=str(exc)
        )

    refresh_prices(assets)

    records = []

    for leg in legs:

        market = markets.get(leg["ticker"])

        if market is None:

            record = {
                "ticker": leg["ticker"],
                "side": leg["side"],
                "risk": "BATCH MARKET MISSING",
                "usable": False,
                "severity": 0
            }

        else:

            record = observe_leg(
                leg, market, observed_at
            )

        records.append(record)

        log("ACTIVE LEG", **record)

    STATE["observations"] = {
        record["ticker"]: record
        for record in records
    }

    # Rank only the available reference evidence.
    # This is not a probability or cash-out model.

    reference_risks = [
        record for record in records
        if record.get(
            "signed_strike_distance_pct"
        ) is not None
    ]

    reference_risks.sort(
        key=lambda record: (
            record["signed_strike_distance_pct"]
        )
    )

    reversals = [
        record for record in records
        if record.get("reversal") in (
            "ADVERSE REFERENCE STRIKE CROSS",
            "FAVORABLE REFERENCE STRIKE CROSS"
        )
        or record.get("momentum_signal") in (
            "POTENTIAL ADVERSE REVERSAL",
            "POTENTIAL FAVORABLE REVERSAL"
        )
    ]

    usable = sum(
        bool(record.get("usable"))
        for record in records
    )

    wins = sum(
        record.get("risk") == "SETTLED WIN"
        for record in records
    )

    losses = sum(
        record.get("risk") == "SETTLED LOSS"
        for record in records
    )

    # Recheck source freshness after network calls.

    current_references = [
        record for record in reference_risks
        if fresh_price(record.get("asset"))
    ]

    current_tickers = {
        record["ticker"]
        for record in current_references
    }

    reversals = [
        record for record in reversals
        if record["ticker"] in current_tickers
    ]

    unknown = [
        record["ticker"]
        for record in records
        if record["ticker"] not in current_tickers
        and record.get("risk") not in (
            "SETTLED WIN", "SETTLED LOSS"
        )
    ]

    log(
        "ACTIVE COMBO SUMMARY",
        ticker=combo["ticker"],
        total_legs=len(legs),
        batch_markets_returned=len(markets),
        usable_market_snapshots=usable,
        quote_timestamp_verified=False,
        reference_price_coverage=len(
            current_references
        ),
        settled_wins=wins,
        settled_losses=losses,
        unknown_reference_legs=unknown,
        weakest_reference_legs=current_references[:5],
        reversal_signals=reversals,
        combo_market_retrieved=bool(combo_market),
        combo_orderbook_retrieved=bool(book),
        combo_best_yes_bid=book.get(
            "best_yes_bid"
        ),
        combo_best_yes_bid_quantity=book.get(
            "best_yes_bid_quantity"
        ),
        coverage_complete=False,
        cashout="NOT VERIFIED",
        joint_probability="NOT ESTIMATED",
        recommendation="NOT GENERATED",
        mode="SHADOW READ ONLY"
    )

    engine["save_state"]()


engine["scan_combo"] = scan_combo


# ==================================================
# START V11.2
# ==================================================

log(
    "ACTIVE GUARDIAN STARTUP",
    version="V11.2",
    base_commit=PIN,
    shadow_mode=True,
    trading_enabled=False,
    telegram_enabled=False,
    separate_combo_market=True,
    separate_orderbook=True,
    independent_prices=True,
    strike_distance=True,
    reversal_detection=True,
    twelve_data_configured=bool(TWELVE_KEY)
)

engine["main"]()
