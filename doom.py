# ==========================================================
# DOOM V13.2 - AUTOMATIC POSITION GUARDIAN
# Existing scanner and screenshot engine
# Shadow testing only
# No automated trading
# ==========================================================

import os
import time
import json
import tempfile
import urllib.request

from pathlib import Path
from decimal import Decimal
from datetime import datetime
from zoneinfo import ZoneInfo

VERSION = "DOOM V13.2 AUTO GUARDIAN"

BASE_COMMIT = (
    "48b01b11f9a5f2d5a1bd25e9f4e05336493600a7"
)

BASE_URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    + BASE_COMMIT + "/doom.py"
)

os.environ["DOOM_SHADOW_MODE"] = "1"
os.environ["DOOM_V13_LIVE"] = "0"
os.environ["DOOM_UNIFIED_LIVE"] = "0"

MIN_REMAINING = 30
MAX_TIMER_DRIFT = 25
MAX_LEGS = 21


def log(event, **data):

    print(
        VERSION,
        event,
        json.dumps(data, default=str),
        flush=True
    )


def reject(reason):

    return None, reason


# ==========================================================
# VERIFY COMPLETE SCREENSHOT
# ==========================================================

def validate_screenshot(result):

    if not result:
        return reject("Screenshot not recognized")

    total = result.get("total")
    legs = result.get("legs", {})
    countdown = result.get("countdown")
    window = result.get("window")

    if not isinstance(total, int):
        return reject("Unknown combo size")

    if not 2 <= total <= MAX_LEGS:
        return reject("Invalid combo size")

    if len(legs) != total:
        return reject(
            f"Only {len(legs)}/{total} legs visible"
        )

    if countdown is None:
        return reject("Countdown not verified")

    if not MIN_REMAINING <= countdown <= 900:
        return reject("Insufficient remaining time")

    if not window:
        return reject("Expiry window not verified")

    for asset, row in legs.items():

        if row.get("side") not in ("yes", "no"):
            return reject(
                f"{asset} direction unverified"
            )

        if not row.get("ocr_confirmed"):
            return reject(
                f"{asset} OCR confirmation missing"
            )

        try:

            if Decimal(row["strike"]) <= 0:
                return reject("Invalid strike")

        except Exception:
            return reject("Invalid strike")

    return legs, None


# ==========================================================
# VERIFY LIVE CONTRACT MATCH
# ==========================================================

def strike_matches(displayed, actual):

    try:

        expected = Decimal(str(displayed))
        observed = Decimal(str(actual))

        if not expected.is_finite():
            return False

        if not observed.is_finite():
            return False

        precision = expected.as_tuple().exponent

        tolerance = (
            Decimal(10) ** precision
        ) / Decimal(2)

        return (
            abs(expected - observed)
            <= tolerance
        )

    except Exception:

        return False


def match_position(engine, result, received):

    selected, error = validate_screenshot(result)

    if error:
        return reject(error)

    expected_expiry = (
        received + result["countdown"]
    )

    if expected_expiry - time.time() < MIN_REMAINING:
        return reject("Screenshot too late")

    contracts = []
    expiries = set()

    for asset, row in selected.items():

        data = engine["kalshi"](
            "/markets",
            {
                "series_ticker": (
                    "KX" + asset + "15M"
                ),
                "status": "open",
                "limit": 100
            }
        )

        if not isinstance(data, dict):
            return reject(
                f"{asset} market unavailable"
            )

        if data.get("cursor"):
            return reject(
                f"{asset} incomplete market search"
            )

        matches = []

        for market in data.get("markets", []):

            ticker = market.get("ticker", "")

            if engine["asset_of"](ticker) != asset:
                continue

            if not engine["active_market"](market):
                continue

            if market.get("cap_strike") is not None:
                continue

            if not strike_matches(
                row["strike"],
                market.get("floor_strike")
            ):
                continue

            expiry = engine["epoch"](
                market.get("close_time")
            )

            if expiry is None:
                continue

            if abs(
                expiry - expected_expiry
            ) > MAX_TIMER_DRIFT:
                continue

            displayed_window = datetime.fromtimestamp(
                expiry,
                ZoneInfo("America/New_York")
            ).strftime(
                "%I:%M %p ET"
            ).lstrip("0")

            if displayed_window != result["window"]:
                continue

            matches.append((ticker, expiry))

        if len(matches) != 1:
            return reject(
                f"{asset} contract not uniquely verified"
            )

        ticker, expiry = matches[0]

        expiries.add(expiry)

        contracts.append({
            "ticker": ticker,
            "side": row["side"]
        })

    if len(expiries) != 1:
        return reject("Mixed expiry windows")

    expiry = next(iter(expiries))

    if expiry - time.time() < MIN_REMAINING:
        return reject("Contract window ending")

    return {
        "ticker": None,
        "legs": contracts,
        "expiry": expiry,
        "previous": {},
        "cursor": 0,
        "last_alert": 0,
        "last_signal": "",
        "registered": time.time()
    }, None


# ==========================================================
# REGISTER WITH EXISTING GUARDIAN
# ==========================================================

def register_position(
    engine,
    guardian,
    chat,
    result,
    received
):

    position, error = match_position(
        engine,
        result,
        received
    )

    if error:

        engine["send"](
            chat,
            "UNVERIFIED | " + error
        )

        log(
            "POSITION REJECTED",
            reason=error
        )

        return False

    with guardian["LOCK"]:

        guardian["POSITIONS"][chat] = position

        guardian["save_positions"]()

    log(
        "POSITION REGISTERED",
        legs=len(position["legs"]),
        expiry=position["expiry"],
        trading=False
    )

    engine["send"](
        chat,
        "GUARDIAN ACTIVE | "
        f"{len(position['legs'])} legs matched.\n"
        "Monitoring reference-price risk.\n"
        "Ownership and cash-out unverified."
    )

    return True


# ==========================================================
# SCREENSHOT HANDLER
# ==========================================================

def install_auto_reader(
    engine,
    guardian,
    reader
):

    original = engine["handle"]

    def handle(message):

        chat = str(
            message.get("chat", {}).get("id", "")
        )

        if chat != str(engine["OWNER"]):
            return

        photos = message.get("photo", [])

        document = message.get("document", {})

        file_id = None

        if photos:

            file_id = photos[-1]["file_id"]

        elif document.get(
            "mime_type", ""
        ).startswith("image/"):

            file_id = document.get("file_id")

        if not file_id:
            return original(message)

        received = message.get("date")

        if not isinstance(received, (int, float)):

            engine["send"](
                chat,
                "UNVERIFIED | Missing message timestamp"
            )

            return

        age = time.time() - received

        if not -5 <= age <= 30:

            engine["send"](
                chat,
                "UNVERIFIED | Screenshot message stale"
            )

            return

        try:

            with tempfile.TemporaryDirectory() as folder:

                path = Path(folder) / "position.jpg"

                engine["download_image"](
                    file_id,
                    path
                )

                result = reader["read_image"](path)

            register_position(
                engine,
                guardian,
                chat,
                result,
                received
            )

        except Exception as exc:

            log(
                "POSITION ERROR",
                error=type(exc).__name__
            )

            engine["send"](
                chat,
                "UNVERIFIED | Position verification failed"
            )

    engine["handle"] = handle

    log(
        "AUTO GUARDIAN INSTALLED",
        screenshot_registration=True,
        strict_matching=True,
        shadow=True,
        trading=False
    )

    return engine


# ==========================================================
# SAFETY REGRESSION TESTS
# ==========================================================

def self_test():

    assert strike_matches(
        "47186.83",
        "47186.83"
    )

    assert not strike_matches(
        "47186.83",
        "47186.93"
    )

    incomplete = {
        "total": 11,
        "legs": {},
        "countdown": 406,
        "window": "8:30 PM ET"
    }

    assert validate_screenshot(
        incomplete
    )[0] is None

    complete = {
        "total": 2,
        "countdown": 120,
        "window": "8:30 PM ET",
        "legs": {
            "BTC": {
                "strike": "47186.83",
                "side": "yes",
                "ocr_confirmed": True
            },
            "SOL": {
                "strike": "57.4277",
                "side": "no",
                "ocr_confirmed": True
            }
        }
    }

    assert validate_screenshot(
        complete
    )[0] is not None

    complete["legs"]["BTC"]["side"] = "unknown"

    assert validate_screenshot(
        complete
    )[0] is None

    log(
        "AUTO GUARDIAN SELF TEST PASSED",
        strike_matching=True,
        incomplete_combo_rejection=True,
        direction_validation=True
    )


# ==========================================================
# LOAD VERIFIED V13.2 BASE
# ==========================================================

def main():

    self_test()

    with urllib.request.urlopen(
        BASE_URL,
        timeout=40
    ) as response:

        source = response.read().decode("utf-8")

    if "def install_reader(" not in source:

        raise RuntimeError(
            "Unexpected V13.2 source"
        )

    reader = {
        "__name__": "doom_v132_base",
        "__file__": "/app/doom.py"
    }

    exec(
        compile(
            source,
            "doom_v132_base.py",
            "exec"
        ),
        reader
    )

    original_reader = reader["install_reader"]

    def upgraded_reader(engine):

        engine = original_reader(engine)

        # Existing V13 handler closes over its
        # Guardian module globals.

        previous = engine["handle"]

        guardian = None

        for cell in previous.__closure__ or ():

            candidate = cell.cell_contents

            if not callable(candidate):
                continue

            namespace = getattr(
                candidate,
                "__globals__",
                {}
            )

            if (
                "POSITIONS" in namespace
                and "LOCK" in namespace
                and "save_positions" in namespace
            ):

                guardian = namespace
                break

        if guardian is None:

            raise RuntimeError(
                "Guardian namespace not found"
            )

        return install_auto_reader(
            engine,
            guardian,
            reader
        )

    reader["install_reader"] = upgraded_reader

    log(
        "STARTUP",
        pinned_base=BASE_COMMIT,
        shadow=True,
        trading=False
    )

    reader["main"]()


if __name__ == "__main__":

    main()
