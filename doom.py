
# ==================================================
# DOOM V11.1 - AUTOMATIC COMBO GUARDIAN
# PUBLIC DISCOVERY | BATCH MONITORING
# SHADOW ONLY | READ ONLY | NO TRADING
# ==================================================

import os
import re
import json
import time
import math
import email.utils
import urllib.request
import urllib.parse
import urllib.error

from pathlib import Path
from datetime import datetime, timezone


os.environ["DOOM_SHADOW_MODE"] = "1"

VERSION = "V11.1"

API = (
    "https://external-api.kalshi.com"
    "/trade-api/v2"
)

STATE_DIR = Path("/app/data/v111-guardian")
STATE_DIR.mkdir(parents=True, exist_ok=True)

STATE_FILE = STATE_DIR / "guardian.json"

INTERVAL = 10
MIN_REQUEST_INTERVAL = 2
REQUEST_BUDGET = 4

MAX_LEGS = 50
TARGET_MIN_LEGS = 17
TARGET_MAX_LEGS = 21

DISCOVERY_LIMIT = 100
DISCOVERY_INTERVAL = 30

MAX_QUOTE_AGE = 30
MAX_HISTORY_AGE = 60

LAST_REQUEST = 0.0
REQUEST_COUNT = 0

MANUAL_TICKER = os.environ.get(
    "DOOM_COMBO_TICKER", ""
).strip()

ASSETS = {
    "BTC", "ETH", "SOL", "XRP", "DOGE",
    "BNB", "ZEC", "NEAR", "ADA", "AVAX",
    "HYPE", "TON", "LTC",
    "GOLD", "SILVER", "COPPER",
    "PLATINUM", "PALLADIUM",
    "BRENT", "WTI", "NATGAS",
    "COFFEE", "OIL",
    "AUDUSD", "EURUSD", "GBPUSD",
    "USDCAD", "USDJPY", "USDMXN",
    "USDCHF", "USDCNH", "USDCNY",
    "NZDUSD", "USDHKD", "USDSGD",
    "USDZAR", "USDTRY", "USDINR",
    "USDKRW", "USDPLN", "USDTHB"
}


def utc():

    return datetime.now(
        timezone.utc
    ).isoformat()


def log(event, **data):

    print(
        VERSION + " " + event + ": " +
        json.dumps(
            {"time": utc(), **data},
            default=str
        ),
        flush=True
    )


def number(value):

    try:

        result = float(value)

        if math.isfinite(result):
            return result

    except (ValueError, TypeError):
        pass

    return None


def timestamp(value):

    try:

        dt = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if dt.tzinfo is not None:
            return dt.timestamp()

    except Exception:
        pass

    return None


def valid_ticker(value):

    return (
        isinstance(value, str)
        and re.fullmatch(
            r"[A-Za-z0-9_.-]{1,300}",
            value
        ) is not None
    )


def load_state():

    try:

        data = json.loads(
            STATE_FILE.read_text()
        )

        if isinstance(data, dict):
            return data

    except Exception:
        pass

    return {}


STATE = load_state()


def save_state():

    temp = STATE_FILE.with_suffix(".tmp")

    temp.write_text(
        json.dumps(STATE, indent=2)
    )

    os.replace(temp, STATE_FILE)


def cooling():

    return time.time() < float(
        STATE.get("cooldown_until", 0)
    )


def set_cooldown(headers):

    delay = 120

    retry = headers.get("Retry-After")

    if retry:

        try:

            delay = max(
                delay, float(retry)
            )

        except Exception:

            try:

                dt = (
                    email.utils
                    .parsedate_to_datetime(retry)
                )

                delay = max(
                    delay,
                    dt.timestamp() - time.time()
                )

            except Exception:
                pass

    STATE["cooldown_until"] = (
        time.time() + delay
    )

    save_state()

    log(
        "RATE LIMIT",
        cooldown_seconds=round(delay)
    )


# ==================================================
# READ ONLY API CLIENT
# ==================================================

def api_get(path, params=None):

    global LAST_REQUEST
    global REQUEST_COUNT

    if not (
        path == "/markets"
        or path.startswith("/markets/")
    ):

        raise ValueError(
            "Endpoint not permitted"
        )

    if cooling():
        raise RuntimeError("API cooldown active")

    if REQUEST_COUNT >= REQUEST_BUDGET:
        raise RuntimeError("Request budget reached")

    elapsed = (
        time.monotonic() - LAST_REQUEST
    )

    delay = max(
        0, MIN_REQUEST_INTERVAL - elapsed
    )

    if delay:
        time.sleep(delay)

    url = API + path

    if params:

        url += "?" + urllib.parse.urlencode(
            params
        )

    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "User-Agent": "DOOM-V11.1-Guardian",
            "Cache-Control": "no-cache"
        }
    )

    REQUEST_COUNT += 1
    LAST_REQUEST = time.monotonic()

    try:

        with urllib.request.urlopen(
            request,
            timeout=8
        ) as response:

            data = json.load(response)

    except urllib.error.HTTPError as exc:

        if exc.code == 429:
            set_cooldown(exc.headers)

        raise RuntimeError(
            "Kalshi HTTP " + str(exc.code)
        )

    if not isinstance(data, dict):

        raise ValueError(
            "Unexpected API response"
        )

    return data


def get_market(ticker):

    if not valid_ticker(ticker):
        raise ValueError("Invalid ticker")

    path = "/markets/" + urllib.parse.quote(
        ticker, safe=""
    )

    market = api_get(path).get("market")

    if not isinstance(market, dict):
        raise ValueError("Market unavailable")

    if market.get("ticker") != ticker:
        raise ValueError("Market ticker mismatch")

    return market


# ==================================================
# COMBO LEG VALIDATION
# ==================================================

def parse_legs(market):

    raw = market.get("mve_selected_legs")

    if not isinstance(raw, list):
        return []

    if not 2 <= len(raw) <= MAX_LEGS:
        return []

    legs = []
    seen = set()

    for item in raw:

        if not isinstance(item, dict):
            return []

        ticker = item.get("market_ticker")

        side = str(
            item.get("side", "")
        ).lower()

        if not valid_ticker(ticker):
            return []

        if side not in ("yes", "no"):
            return []

        if ticker in seen:
            return []

        seen.add(ticker)

        legs.append({
            "ticker": ticker,
            "side": side,
            "event_ticker": item.get(
                "event_ticker"
            )
        })

    return legs


def asset_name(ticker):

    prefix = ticker.upper().split("-")[0]

    for asset in sorted(
        ASSETS, key=len, reverse=True
    ):

        if prefix == "KX" + asset + "15M":
            return asset

    return None


def active_market(market):

    close = timestamp(
        market.get("close_time")
    )

    status = str(
        market.get("status", "")
    ).lower()

    return (
        status in ("active", "open")
        and close is not None
        and close > time.time()
    )


def candidate_score(market):

    if not active_market(market):
        return None

    legs = parse_legs(market)

    if not legs:
        return None

    recognized = sum(
        asset_name(leg["ticker"]) is not None
        for leg in legs
    )

    if recognized != len(legs):
        return None

    close = timestamp(
        market.get("close_time")
    )

    remaining = close - time.time()

    if not 30 <= remaining <= 900:
        return None

    target = (
        TARGET_MIN_LEGS <= len(legs)
        <= TARGET_MAX_LEGS
    )

    return (
        int(target),
        -abs(21 - len(legs)),
        remaining
    )


# ==================================================
# AUTOMATIC PUBLIC COMBO DISCOVERY
# ==================================================

def discover_combo():

    now = time.time()

    if now < STATE.get(
        "next_discovery", 0
    ):

        return None

    STATE["next_discovery"] = (
        now + DISCOVERY_INTERVAL
    )

    params = {
        "mve_filter": "only",
        "status": "open",
        "limit": DISCOVERY_LIMIT
    }

    cursor = STATE.get(
        "discovery_cursor", ""
    )

    if cursor:
        params["cursor"] = cursor

    data = api_get(
        "/markets", params
    )

    markets = data.get("markets")

    if not isinstance(markets, list):

        raise ValueError(
            "Discovery response missing markets"
        )

    STATE["discovery_cursor"] = (
        data.get("cursor") or ""
    )

    candidates = []

    for market in markets:

        if not isinstance(market, dict):
            continue

        if not valid_ticker(
            market.get("ticker")
        ):
            continue

        score = candidate_score(market)

        if score is not None:

            candidates.append(
                (score, market)
            )

    log(
        "DISCOVERY",
        markets_returned=len(markets),
        eligible_combos=len(candidates),
        more_pages=bool(
            STATE["discovery_cursor"]
        )
    )

    save_state()

    if not candidates:
        return None

    candidates.sort(
        key=lambda item: item[0],
        reverse=True
    )

    return candidates[0][1]


def register_combo(market, source):

    legs = parse_legs(market)

    if not legs:
        raise ValueError("Invalid combo legs")

    if not active_market(market):
        raise ValueError("Combo is not active")

    ticker = market.get("ticker")

    if not valid_ticker(ticker):
        raise ValueError("Invalid combo ticker")

    STATE["combo"] = {
        "ticker": ticker,
        "source": source,
        "registered_at": utc(),
        "close_time": market.get(
            "close_time"
        ),
        "legs": legs
    }

    STATE["observations"] = {}

    save_state()

    log(
        "COMBO REGISTERED",
        ticker=ticker,
        source=source,
        leg_count=len(legs),
        close_time=market.get("close_time"),
        legs=legs
    )


# ==================================================
# BATCH MARKET RETRIEVAL
# ==================================================

def batch_markets(tickers):

    if not tickers:
        return {}

    if len(tickers) > MAX_LEGS + 1:
        raise ValueError("Batch too large")

    if not all(
        valid_ticker(t) for t in tickers
    ):

        raise ValueError(
            "Invalid batch ticker"
        )

    requested = set(tickers)

    data = api_get(
        "/markets",
        {
            "tickers": ",".join(tickers),
            "limit": 100
        }
    )

    markets = data.get("markets")

    if not isinstance(markets, list):

        raise ValueError(
            "Batch response missing markets"
        )

    found = {}

    for market in markets:

        if not isinstance(market, dict):
            continue

        ticker = market.get("ticker")

        if ticker in requested:

            if ticker in found:

                raise ValueError(
                    "Duplicate batch market"
                )

            found[ticker] = market

    missing = requested - set(found)

    log(
        "BATCH",
        requested=len(requested),
        returned=len(found),
        missing=sorted(missing),
        more_pages=bool(data.get("cursor"))
    )

    return found


# ==================================================
# QUOTE VALIDATION
# ==================================================

def quote(market, side, kind):

    value = number(
        market.get(
            side + "_" + kind + "_dollars"
        )
    )

    if value is None:

        legacy = number(
            market.get(side + "_" + kind)
        )

        if legacy is not None:
            value = legacy / 100

    if value is None:
        return None

    if not 0 <= value <= 1:
        return None

    return value


def observe_leg(leg, market, observed_at):

    ticker = leg["ticker"]
    side = leg["side"]

    bid = quote(market, side, "bid")
    ask = quote(market, side, "ask")

    close = timestamp(
        market.get("close_time")
    )

    updated = timestamp(
        market.get("updated_time")
    )

    exchange_age = None

    if updated is not None:

        exchange_age = (
            observed_at - updated
        )

    previous = STATE.get(
        "observations", {}
    ).get(ticker, {})

    previous_bid = number(
        previous.get("bid")
    )

    previous_time = number(
        previous.get("observed_at")
    )

    change = None

    if (
        previous.get("usable")
        and previous.get("side") == side
        and previous_time is not None
        and 0 <= observed_at - previous_time
        <= MAX_HISTORY_AGE
        and previous_bid is not None
        and bid is not None
    ):

        change = bid - previous_bid

    result = str(
        market.get("result", "")
    ).lower()

    status = str(
        market.get("status", "")
    ).lower()

    remaining = None

    if close is not None:
        remaining = close - observed_at

    usable = False
    risk = "UNVERIFIED"
    severity = 0

    if result in ("yes", "no"):

        if result == side:

            risk = "SETTLED WIN"

        else:

            risk = "SETTLED LOSS"
            severity = 100

    elif (
        status not in ("active", "open")
        or remaining is None
        or remaining <= 0
    ):

        risk = "CLOSED OR UNVERIFIED"

    elif bid is None or ask is None:

        risk = "QUOTE UNAVAILABLE"

    elif bid > ask:

        risk = "INCONSISTENT QUOTE"

    elif exchange_age is None:

        risk = "EXCHANGE TIMESTAMP MISSING"

    elif not -5 <= exchange_age <= MAX_QUOTE_AGE:

        risk = "EXCHANGE UPDATE STALE"

    else:

        usable = True

        if bid == 0:

            risk = "NO POSITIVE BID"
            severity = 90

        elif bid <= 0.10:

            risk = "VERY LOW SELECTED BID"
            severity = 85

        elif change is not None and change <= -0.15:

            risk = "SHARP BID DECLINE"
            severity = 80

        elif bid <= 0.25:

            risk = "LOW SELECTED BID"
            severity = 70

        elif change is not None and change <= -0.08:

            risk = "BID WEAKENING"
            severity = 60

        elif ask - bid >= 0.20:

            risk = "WIDE SPREAD"
            severity = 40

        else:

            risk = "NO QUOTE WARNING"
            severity = 10

    return {
        "ticker": ticker,
        "asset": asset_name(ticker),
        "title": market.get("title"),
        "side": side,
        "bid": bid,
        "ask": ask,
        "bid_change": change,
        "spread": (
            ask - bid
            if bid is not None
            and ask is not None
            else None
        ),
        "floor_strike": market.get(
            "floor_strike"
        ),
        "cap_strike": market.get(
            "cap_strike"
        ),
        "close_time": market.get(
            "close_time"
        ),
        "remaining_seconds": remaining,
        "exchange_update_age": exchange_age,
        "observed_at": observed_at,
        "status": status,
        "result": result,
        "usable": usable,
        "risk": risk,
        "severity": severity
    }


# ==================================================
# WEAKEST LEG RANKING
# ==================================================

def rank_legs(records):

    eligible = [
        record for record in records
        if record.get("usable")
        or record.get("risk") == "SETTLED LOSS"
    ]

    eligible.sort(
        key=lambda record: (
            -record.get("severity", 0),
            record["bid"]
            if record.get("bid") is not None
            else 1,
            record["bid_change"]
            if record.get("bid_change") is not None
            else 0
        )
    )

    return eligible[:5]


# ==================================================
# COMBO MONITOR
# ==================================================

def scan_combo():

    combo = STATE["combo"]

    legs = combo["legs"]

    tickers = list(dict.fromkeys(
        [leg["ticker"] for leg in legs]
        + [combo["ticker"]]
    ))

    markets = batch_markets(tickers)

    observed_at = time.time()

    records = []

    for leg in legs:

        market = markets.get(
            leg["ticker"]
        )

        if market is None:

            record = {
                "ticker": leg["ticker"],
                "side": leg["side"],
                "risk": "BATCH MARKET MISSING",
                "usable": False,
                "severity": 0,
                "observed_at": observed_at
            }

        else:

            record = observe_leg(
                leg, market, observed_at
            )

        records.append(record)

        log("LEG", **record)

    STATE["observations"] = {
        record["ticker"]: record
        for record in records
    }

    combo_market = markets.get(
        combo["ticker"], {}
    )

    combo_bid = quote(
        combo_market, "yes", "bid"
    )

    combo_ask = quote(
        combo_market, "yes", "ask"
    )

    combo_updated = timestamp(
        combo_market.get("updated_time")
    )

    combo_age = (
        observed_at - combo_updated
        if combo_updated is not None
        else None
    )

    combo_quote_usable = (
        active_market(combo_market)
        and combo_bid is not None
        and combo_ask is not None
        and combo_bid <= combo_ask
        and combo_age is not None
        and -5 <= combo_age <= MAX_QUOTE_AGE
    )

    usable = sum(
        bool(record.get("usable"))
        for record in records
    )

    settled_wins = sum(
        record.get("risk") == "SETTLED WIN"
        for record in records
    )

    settled_losses = sum(
        record.get("risk") == "SETTLED LOSS"
        for record in records
    )

    coverage_complete = (
        usable + settled_wins + settled_losses
        == len(legs)
    )

    unknown = [
        {
            "ticker": record["ticker"],
            "risk": record["risk"]
        }
        for record in records
        if not record.get("usable")
        and record.get("risk") not in (
            "SETTLED WIN",
            "SETTLED LOSS"
        )
    ]

    weakest = rank_legs(records)

    warnings = [
        record for record in weakest
        if record.get("severity", 0) >= 40
    ]

    if settled_losses:

        risk_state = "SETTLED LEG LOSS OBSERVED"

    elif not coverage_complete:

        risk_state = "INCOMPLETE DATA"

    elif warnings:

        risk_state = "QUOTE WARNINGS PRESENT"

    else:

        risk_state = "NO QUOTE WARNING"

    log(
        "COMBO SUMMARY",
        combo=combo["ticker"],
        source=combo["source"],
        total_legs=len(legs),
        usable_quote_snapshots=usable,
        settled_wins=settled_wins,
        settled_losses=settled_losses,
        unknown_legs=unknown,
        coverage_complete=coverage_complete,
        risk_state=risk_state,
        weakest_legs=weakest,
        combo_yes_bid=(
            combo_bid
            if combo_quote_usable
            else None
        ),
        combo_yes_ask=(
            combo_ask
            if combo_quote_usable
            else None
        ),
        combo_market_update_age=combo_age,
        cashout="NOT VERIFIED",
        joint_probability="NOT ESTIMATED",
        requests=REQUEST_COUNT,
        cooldown=cooling(),
        mode="SHADOW READ ONLY"
    )

    save_state()


# ==================================================
# MAIN WORKER
# ==================================================

def main():

    global REQUEST_COUNT

    log(
        "STARTUP",
        version=VERSION,
        mode="SHADOW READ ONLY",
        trading_enabled=False,
        telegram_enabled=False,
        interval_seconds=INTERVAL,
        request_budget=REQUEST_BUDGET,
        manual_mode=bool(MANUAL_TICKER)
    )

    while True:

        start = time.monotonic()

        REQUEST_COUNT = 0

        try:

            if cooling():

                log(
                    "COOLDOWN ACTIVE",
                    remaining_seconds=max(
                        0,
                        STATE.get(
                            "cooldown_until", 0
                        ) - time.time()
                    )
                )

            else:

                combo = STATE.get("combo")

                if MANUAL_TICKER:

                    if (
                        not combo
                        or combo.get("ticker")
                        != MANUAL_TICKER
                        or combo.get("source")
                        != "MANUAL"
                    ):

                        market = get_market(
                            MANUAL_TICKER
                        )

                        register_combo(
                            market, "MANUAL"
                        )

                        combo = STATE["combo"]

                else:

                    if (
                        combo
                        and combo.get("source")
                        != "AUTO PUBLIC"
                    ):

                        STATE.pop("combo", None)
                        STATE["observations"] = {}
                        combo = None

                    if combo:

                        close = timestamp(
                            combo.get("close_time")
                        )

                        if (
                            close is None
                            or close <= time.time()
                        ):

                            log(
                                "COMBO EXPIRED",
                                ticker=combo["ticker"]
                            )

                            STATE.pop("combo", None)
                            STATE["observations"] = {}
                            STATE["next_discovery"] = 0

                            combo = None

                    if not combo:

                        market = discover_combo()

                        if market is not None:

                            register_combo(
                                market,
                                "AUTO PUBLIC"
                            )

                            combo = STATE["combo"]

                if combo:

                    scan_combo()

                else:

                    log(
                        "AWAITING PUBLIC COMBO",
                        requests=REQUEST_COUNT,
                        coverage_complete=False
                    )

        except Exception as exc:

            log(
                "WORKER ERROR",
                error=str(exc),
                requests=REQUEST_COUNT,
                coverage_complete=False,
                cashout="NOT VERIFIED"
            )

        elapsed = time.monotonic() - start

        time.sleep(
            max(1, INTERVAL - elapsed)
        )


if __name__ == "__main__":
    main()
