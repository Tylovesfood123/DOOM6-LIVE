
# ==========================================================
# DOOM V13 - STAY / EXIT GUARDIAN
# Existing Telegram bot
# Screenshot intelligence + active position monitoring
# Read-only. No automated trading.
# ==========================================================

import os
import re
import time
import json
import hashlib
import tempfile
import threading
import urllib.request

from pathlib import Path
from decimal import Decimal

VERSION = "DOOM V13 GUARDIAN"

REPO = "Tylovesfood123/DOOM6-LIVE"

BASE_PIN = (
    "cdf061611e8404be60a1c3d04c96c3bcdb8fb264"
)

BASE_URL = (
    "https://raw.githubusercontent.com/"
    + REPO + "/" + BASE_PIN + "/doom.py"
)

# Shadow deployment is the default.
# Production requires both explicit flags.

LIVE = (
    os.getenv("DOOM_SHADOW_MODE") == "0"
    and os.getenv("DOOM_V13_LIVE") == "1"
)

os.environ["DOOM_SHADOW_MODE"] = (
    "0" if LIVE else "1"
)

os.environ["DOOM_UNIFIED_LIVE"] = (
    "1" if LIVE else "0"
)

INTERVAL = 10
ALERT_INTERVAL = 20
PRICE_MAX_AGE = 20
MAX_LEGS = 21
MIN_LEGS = 2

# Risk thresholds are experimental.
NEAR_STRIKE_PCT = 0.03
WEAKENING_PCT = 0.02

POSITIONS = {}
IMAGE_HASHES = {}
LAST_REQUEST = {}
COOLDOWN = {}

LOCK = threading.RLock()

STATE_DIR = Path(
    "/app/data/v13-live"
    if LIVE
    else "/app/data/v13-shadow"
)

STATE_FILE = STATE_DIR / "positions.json"


def log(event, **data):

    print(
        VERSION,
        event,
        json.dumps(data, default=str),
        flush=True
    )


def number(value):

    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def save_positions():

    with LOCK:

        STATE_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        temporary = STATE_FILE.with_suffix(
            ".tmp"
        )

        temporary.write_text(
            json.dumps(POSITIONS)
        )

        temporary.replace(STATE_FILE)


def load_positions():

    if not STATE_FILE.exists():
        return

    try:

        data = json.loads(
            STATE_FILE.read_text()
        )

        if isinstance(data, dict):
            POSITIONS.update(data)

    except Exception as exc:

        log(
            "STATE LOAD ERROR",
            error=type(exc).__name__
        )


# ==========================================================
# PINNED SOURCE LOADER
# ==========================================================

def fetch_source(url):

    for attempt in range(5):

        try:

            with urllib.request.urlopen(
                url,
                timeout=40
            ) as response:

                return response.read().decode(
                    "utf-8"
                )

        except Exception:

            if attempt == 4:
                raise

            time.sleep(
                min(30, 2 ** attempt)
            )


# ==========================================================
# API PROTECTION
# ==========================================================

def install_api_protection(engine):

    original = engine["request_json"]

    api_lock = threading.RLock()

    def protected(*args, **kwargs):

        # Preserve the inherited API signature.
        # Serialize Guardian requests to reduce bursts.

        with api_lock:

            now = time.monotonic()

            wait = 1.2 - (
                now - LAST_REQUEST.get(
                    "guardian", 0
                )
            )

            if wait > 0:
                time.sleep(wait)

            try:

                return original(
                    *args, **kwargs
                )

            finally:

                LAST_REQUEST["guardian"] = (
                    time.monotonic()
                )

    engine["request_json"] = protected


# ==========================================================
# POSITION REGISTRATION
# ==========================================================

def register_combo(engine, chat, ticker):

    ticker = ticker.upper().strip()

    if not re.fullmatch(
        r"[A-Z0-9-]{5,250}",
        ticker
    ):

        engine["send"](
            chat,
            "Invalid combo ticker."
        )

        return

    market = engine["get_market"](ticker)

    if not market or not engine[
        "active_market"
    ](market):

        engine["send"](
            chat,
            "UNVERIFIED | Combo unavailable "
            "or inactive."
        )

        return

    legs = []

    for leg in market.get(
        "mve_selected_legs", []
    ):

        market_ticker = leg.get(
            "market_ticker"
        )

        side = leg.get("side")

        if (
            market_ticker
            and side in ("yes", "no")
        ):

            legs.append({
                "ticker": market_ticker,
                "side": side
            })

    if not MIN_LEGS <= len(legs) <= MAX_LEGS:

        engine["send"](
            chat,
            "UNVERIFIED | Unsupported "
            "position size."
        )

        return

    if len({
        leg["ticker"]
        for leg in legs
    }) != len(legs):

        engine["send"](
            chat,
            "UNVERIFIED | Duplicate legs."
        )

        return

    expiry = engine["epoch"](
        market.get("close_time")
    )

    if expiry is None or expiry <= time.time():

        engine["send"](
            chat,
            "UNVERIFIED | Invalid expiry."
        )

        return

    with LOCK:

        POSITIONS[chat] = {
            "ticker": ticker,
            "legs": legs,
            "expiry": expiry,
            "previous": {},
            "cursor": 0,
            "last_alert": 0,
            "last_signal": "",
            "registered": time.time()
        }

        save_positions()

    engine["send"](
        chat,
        "DOOM V13 | GUARDIAN ACTIVE\n"
        f"Legs: {len(legs)}\n"
        f"Combo: {ticker}\n"
        "Monitoring automatically.\n"
        "No automated trades."
    )


# ==========================================================
# SCREENSHOT SELECTED-LEG CAPTION
# ==========================================================

def parse_selected(text):

    selected = {}

    pattern = (
        r"\b([A-Z][A-Z0-9/]{1,15})"
        r"\s+(UP|DOWN|YES|NO)\b"
    )

    for asset, side in re.findall(
        pattern,
        text.upper()
    ):

        asset = asset.replace("/", "")

        direction = (
            "yes"
            if side in ("UP", "YES")
            else "no"
        )

        if (
            asset in selected
            and selected[asset] != direction
        ):

            raise ValueError(
                "Conflicting selected directions"
            )

        selected[asset] = direction

    return selected


def register_screenshot_position(
    engine,
    chat,
    session,
    selected
):

    if not MIN_LEGS <= len(selected) <= MAX_LEGS:

        engine["send"](
            chat,
            "UNVERIFIED | Select 2–21 legs."
        )

        return

    cards = session.get("cards", {})

    missing = set(selected) - set(cards)

    if missing:

        engine["send"](
            chat,
            "UNVERIFIED | Missing screenshot "
            "cards: " + ", ".join(sorted(missing))
        )

        return

    directory = engine["directory"]()

    matched = engine["match_targets"](
        session,
        directory
    )

    legs = []
    expiries = set()
    found = set()

    for ticker, market in matched.items():

        asset = engine["asset_of"](ticker)

        if asset not in selected:
            continue

        expiry = engine["epoch"](
            market.get("close_time")
        )

        if expiry is None:
            continue

        if asset in found:

            engine["send"](
                chat,
                "UNVERIFIED | Ambiguous contract."
            )

            return

        found.add(asset)
        expiries.add(expiry)

        legs.append({
            "ticker": ticker,
            "side": selected[asset]
        })

    if found != set(selected):

        engine["send"](
            chat,
            "UNVERIFIED | Could not match "
            "every selected leg."
        )

        return

    if len(expiries) != 1:

        engine["send"](
            chat,
            "UNVERIFIED | Mixed expiry windows."
        )

        return

    expiry = next(iter(expiries))

    if expiry <= time.time():
        return

    with LOCK:

        POSITIONS[chat] = {
            "ticker": None,
            "legs": legs,
            "expiry": expiry,
            "previous": {},
            "cursor": 0,
            "last_alert": 0,
            "last_signal": "",
            "registered": time.time()
        }

        save_positions()

    engine["send"](
        chat,
        "DOOM V13 | GUARDIAN ACTIVE\n"
        f"Selected legs: {len(legs)}\n"
        "Contract matching completed.\n"
        "Combo cash-out quote unavailable.\n"
        "Monitoring automatically."
    )


# ==========================================================
# RISK CLASSIFICATION
# ==========================================================

def classify(rows, total, settled_losses=0):

    if settled_losses:

        return (
            "SETTLED ADVERSE LEG",
            "At least one registered leg "
            "has settled against its direction."
        )

    crossings = [
        row for row in rows
        if row["crossing"]
    ]

    adverse = [
        row for row in rows
        if row["distance"] < 0
    ]

    weakening = [
        row for row in rows
        if row["weakening"]
        and row["distance"] <= NEAR_STRIKE_PCT
    ]

    if crossings:

        return (
            "EXIT WARNING",
            "Adverse reference-price strike "
            "crossing detected."
        )

    if adverse:

        return (
            "EXIT WARNING",
            "One or more monitored reference "
            "prices are on the adverse side."
        )

    if weakening:

        return (
            "EXIT WARNING",
            "A near-strike leg is weakening."
        )

    if len(rows) != total:

        return (
            "UNVERIFIED",
            "Incomplete fresh price coverage."
        )

    if any(
        row["distance"] <= NEAR_STRIKE_PCT
        for row in rows
    ):

        return (
            "CAUTION",
            "At least one leg is near its strike."
        )

    return (
        "STAY WATCH",
        "All monitored reference prices are "
        "currently favorable. Holding value "
        "has not been established."
    )


# ==========================================================
# CONTINUOUS POSITION MONITOR
# ==========================================================

def monitor_position(engine, chat, position):

    remaining = int(
        position["expiry"] - time.time()
    )

    if remaining <= 0:

        with LOCK:

            POSITIONS.pop(chat, None)
            save_positions()

        engine["send"](
            chat,
            "DOOM V13 | WINDOW ENDED\n"
            "Final settlement not verified."
        )

        return

    tickers = [
        leg["ticker"]
        for leg in position["legs"]
    ]

    # One batched request for all selected legs.

    markets = engine["batch_markets"](
        tickers
    )

    assets = sorted({
        engine["asset_of"](ticker)
        for ticker in tickers
        if engine["asset_of"](ticker)
    })

    if assets:

        cursor = position.get(
            "cursor", 0
        )

        count = min(4, len(assets))

        for index in range(count):

            asset = assets[
                (cursor + index)
                % len(assets)
            ]

            try:
                engine["fetch_price"](asset)
            except Exception:
                pass

        position["cursor"] = (
            cursor + count
        ) % len(assets)

    rows = []
    settled_losses = 0
    settled_wins = 0
    unknown = []

    for leg in position["legs"]:

        ticker = leg["ticker"]

        market = markets.get(ticker)

        if not market:

            unknown.append(ticker)
            continue

        result = market.get("result")

        if result in ("yes", "no"):

            if result != leg["side"]:
                settled_losses += 1
            else:
                settled_wins += 1

            continue

        analysis = engine["analyze_market"](
            market
        )

        if not analysis:

            unknown.append(ticker)
            continue

        row = next(
            (
                item for item in analysis
                if item["side"] == leg["side"]
            ),
            None
        )

        if not row:

            unknown.append(ticker)
            continue

        source_time = number(
            row.get("source_time")
        )

        distance = number(
            row.get("distance_pct")
        )

        if (
            source_time is None
            or distance is None
            or not -5 <= (
                time.time() - source_time
            ) <= PRICE_MAX_AGE
        ):

            unknown.append(ticker)
            continue

        previous = position[
            "previous"
        ].get(ticker)

        crossing = False
        weakening = False

        if previous:

            elapsed = (
                source_time
                - previous["time"]
            )

            if 0 < elapsed <= 60:

                crossing = (
                    previous["distance"] > 0
                    and distance < 0
                )

                weakening = (
                    previous["distance"]
                    - distance
                    >= WEAKENING_PCT
                )

        position["previous"][ticker] = {
            "distance": distance,
            "time": source_time
        }

        rows.append({
            "ticker": ticker,
            "asset": row["asset"],
            "side": leg["side"],
            "distance": distance,
            "source_time": source_time,
            "crossing": crossing,
            "weakening": weakening
        })

    # Remove observations that became stale
    # while the other legs were being processed.

    rows = [
        row for row in rows
        if -5 <= (
            time.time() - row["source_time"]
        ) <= PRICE_MAX_AGE
    ]

    rows.sort(
        key=lambda row: row["distance"]
    )

    total = len(tickers)

    signal, reason = classify(
        rows,
        total - settled_wins,
        settled_losses
    )

    combo_bid = None
    bid_quantity = None

    # Retrieve the actual combined orderbook
    # only when a public combo ticker exists.

    if position.get("ticker"):

        try:

            book = engine["orderbook"](
                position["ticker"]
            )

            if book:

                levels = book.get(
                    "levels", {}
                ).get("yes", [])

                if levels:

                    combo_bid, bid_quantity = (
                        levels[0]
                    )

        except Exception:
            pass

    now = time.time()

    remaining = max(
        0,
        int(position["expiry"] - now)
    )

    if remaining == 0:

        with LOCK:

            POSITIONS.pop(chat, None)
            save_positions()

        engine["send"](
            chat,
            "WINDOW ENDED | "
            "Settlement unverified."
        )

        return

    changed = (
        signal != position["last_signal"]
    )

    due = (
        now - position["last_alert"]
        >= ALERT_INTERVAL
    )

    log(
        "POSITION RISK",
        signal=signal,
        coverage=len(rows),
        total=total,
        remaining=remaining,
        trading=False
    )

    if changed or due:

        lines = [
            "DOOM V13 | " + signal,
            "",
            f"Position: {total} legs",
            f"Remaining: {remaining // 60}m "
            f"{remaining % 60}s",
            f"Fresh reference coverage: "
            f"{len(rows)}/{total}",
            f"Settled favorable: {settled_wins}",
            "",
            reason,
            "",
            "WEAKEST MONITORED LEGS"
        ]

        for row in rows[:5]:

            direction = (
                "UP"
                if row["side"] == "yes"
                else "DOWN"
            )

            lines.append(
                f"{row['asset']} {direction} | "
                f"{row['distance']:+.4f}%"
            )

            if row["crossing"]:
                lines.append("Adverse crossing")

            elif row["weakening"]:
                lines.append("Weakening distance")

        lines.extend([
            "",
            f"Combo bid snapshot: {combo_bid}",
            f"Bid quantity: {bid_quantity}",
            "Executable cash-out: unverified",
            "Reference prices may differ "
            "from settlement prices.",
            "No automated trades."
        ])

        engine["send"](
            chat,
            "\n".join(lines)
        )

        position["last_alert"] = now
        position["last_signal"] = signal

    with LOCK:

        if POSITIONS.get(chat) is position:
            save_positions()


def guardian_worker(engine):

    log(
        "GUARDIAN WORKER ONLINE",
        interval=INTERVAL,
        live=LIVE,
        trading=False
    )

    while True:

        with LOCK:

            active = list(
                POSITIONS.items()
            )

        for chat, position in active:

            try:

                monitor_position(
                    engine,
                    chat,
                    position
                )

            except Exception as exc:

                log(
                    "MONITOR ERROR",
                    error=type(exc).__name__
                )

                now = time.time()

                if (
                    now - position.get(
                        "last_alert", 0
                    ) >= ALERT_INTERVAL
                ):

                    engine["send"](
                        chat,
                        "DOOM V13 | UNVERIFIED\n"
                        "Market data unavailable."
                    )

                    position["last_alert"] = now

        time.sleep(INTERVAL)


# ==========================================================
# AUTOMATIC SCREENSHOT PROCESSING
# ==========================================================

def process_image(engine, base, message):

    chat = str(
        message["chat"]["id"]
    )

    photos = message.get("photo", [])

    if photos:

        file_id = photos[-1]["file_id"]

    else:

        file_id = message.get(
            "document", {}
        ).get("file_id")

    if not file_id:
        return

    with tempfile.TemporaryDirectory() as folder:

        path = Path(folder) / "market.jpg"

        engine["download_image"](
            file_id,
            path
        )

        digest = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()

        if IMAGE_HASHES.get(chat) == digest:
            return

        result = engine[
            "read_screenshot"
        ](path)

        IMAGE_HASHES[chat] = digest

    if not result.get("rows"):

        engine["send"](
            chat,
            "UNVERIFIED | Screenshot market "
            "recognition unsuccessful."
        )

        return

    session = base["ingest_result"](
        engine,
        chat,
        result
    )

    caption = message.get(
        "caption", ""
    ).strip()

    combo_match = re.search(
        r"\bKX[A-Z0-9-]{10,250}\b",
        caption.upper()
    )

    if combo_match:

        register_combo(
            engine,
            chat,
            combo_match.group(0)
        )

        return

    try:

        selected = parse_selected(caption)

    except ValueError:

        engine["send"](
            chat,
            "UNVERIFIED | Conflicting "
            "selected directions."
        )

        return

    if selected:

        register_screenshot_position(
            engine,
            chat,
            session,
            selected
        )

        return

    if chat in POSITIONS:

        engine["send"](
            chat,
            "Screenshot received.\n"
            "Guardian monitoring remains active."
        )

        return

    base["screenshot_report"](
        engine,
        chat,
        session
    )

    engine["send"](
        chat,
        "UNVERIFIED | Selected position "
        "not established.\n\n"
        "Send your combo ticker or include "
        "selected directions in the caption.\n"
        "Example: BTC DOWN ETH UP SOL DOWN"
    )


# ==========================================================
# TELEGRAM COMMAND ROUTING
# ==========================================================

def install_guardian(engine, base):

    old_handle = engine["handle"]

    install_api_protection(engine)

    load_positions()

    def handle(message):

        chat = str(
            message.get(
                "chat", {}
            ).get("id", "")
        )

        if chat != engine["OWNER"]:
            return

        document = message.get(
            "document", {}
        )

        if (
            message.get("photo")
            or document.get(
                "mime_type", ""
            ).startswith("image/")
        ):

            process_image(
                engine,
                base,
                message
            )

            return

        text = message.get(
            "text", ""
        ).strip()

        parts = text.split()

        if not parts:
            return

        command = parts[0].split(
            "@"
        )[0].lower()

        if command == "/watch":

            if len(parts) != 2:

                engine["send"](
                    chat,
                    "Use /watch COMBO_TICKER"
                )

                return

            register_combo(
                engine,
                chat,
                parts[1]
            )

            return

        if command == "/positions":

            position = POSITIONS.get(chat)

            if not position:

                engine["send"](
                    chat,
                    "No monitored position."
                )

                return

            engine["send"](
                chat,
                "GUARDIAN ACTIVE\n"
                f"Legs: {len(position['legs'])}\n"
                f"Latest: "
                f"{position['last_signal']}"
            )

            return

        if command == "/stopwatch":

            with LOCK:

                POSITIONS.pop(chat, None)
                save_positions()

            engine["send"](
                chat,
                "Guardian stopped."
            )

            return

        old_handle(message)

    engine["handle"] = handle

    # Replace inherited Guardian worker.
    # Do not start a second Telegram poller.

    engine["guardian_worker"] = (
        lambda: guardian_worker(engine)
    )

    engine["VERSION"] = VERSION

    log(
        "GUARDIAN INSTALLED",
        shadow=not LIVE,
        screenshot_analysis=True,
        stay_exit_monitor=True,
        trading=False
    )

    return engine


# ==========================================================
# SAFETY SELF TESTS
# ==========================================================

def self_test():

    assert parse_selected(
        "BTC DOWN ETH UP SOL DOWN"
    ) == {
        "BTC": "no",
        "ETH": "yes",
        "SOL": "no"
    }

    assert classify([], 17)[0] == (
        "UNVERIFIED"
    )

    adverse = [{
        "distance": -0.1,
        "crossing": True,
        "weakening": True
    }]

    assert classify(
        adverse, 17
    )[0] == "EXIT WARNING"

    favorable = [{
        "distance": 0.2,
        "crossing": False,
        "weakening": False
    }]

    assert classify(
        favorable, 1
    )[0] == "STAY WATCH"

    assert classify(
        favorable, 17
    )[0] == "UNVERIFIED"

    log("GUARDIAN SELF TEST PASSED")


# ==========================================================
# BOOT EXISTING UNIFIED SCANNER
# ==========================================================

def main():

    self_test()

    source = fetch_source(BASE_URL)

    # V12.3 hard-locks shadow mode.
    # Replace only those two exact assignments.

    source = source.replace(
        'os.environ["DOOM_SHADOW_MODE"] = "1"',
        'os.environ["DOOM_SHADOW_MODE"] = '
        '"0" if os.getenv("DOOM_V13_LIVE") '
        '== "1" else "1"'
    )

    source = source.replace(
        'os.environ["DOOM_UNIFIED_LIVE"] = "0"',
        'os.environ["DOOM_UNIFIED_LIVE"] = '
        '"1" if os.getenv("DOOM_V13_LIVE") '
        '== "1" else "0"'
    )

    # Ensure both live flags were explicitly set.

    os.environ["DOOM_V13_LIVE"] = (
        "1" if LIVE else "0"
    )

    base = {
        "__name__": "doom_v123_base",
        "__file__": "/app/doom.py"
    }

    exec(
        compile(
            source,
            "doom_v123_base.py",
            "exec"
        ),
        base
    )

    original_install = base["install_v123"]

    def upgraded_install(engine):

        engine = original_install(engine)

        return install_guardian(
            engine,
            base
        )

    base["install_v123"] = upgraded_install

    base["VERSION"] = VERSION

    log(
        "STARTUP",
        shadow=not LIVE,
        trading=False
    )

    base["main"]()


if __name__ == "__main__":

    main()
