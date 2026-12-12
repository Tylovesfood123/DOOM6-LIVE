import re
import time
from decimal import Decimal

VERSION = "DOOM REVIEW READER"

HEADER = re.compile(
    r"(?im)^[ \t]*([A-Z][A-Z0-9 /]{1,30}?)"
    r"[ \t]*15[ \t]*min\b"
)

TARGET = re.compile(
    r"(?i)Target\s+Price\s*:\s*\$?"
    r"(\d[\d,]*(?:\.\d+)?)"
)

COUNT = re.compile(
    r"(?i)(?:Combo\s*[·•:.-]?\s*(\d+)\s*picks"
    r"|(\d+)\s*MARKET\s*COMBO)"
)

ALIASES = {
    "BRENT CRUDE OIL": "BRENT",
    "NATURAL GAS": "NATGAS",
    "WTI OIL": "WTI",
    "BITCOIN": "BTC",
    "ETHEREUM": "ETH",
    "SOLANA": "SOL"
}

ASSETS = {
    "BTC", "ETH", "SOL", "XRP",
    "DOGE", "BNB", "HYPE", "NEAR",
    "ZEC", "ADA", "AVAX", "LTC",
    "BRENT", "WTI", "NATGAS",
    "GOLD", "SILVER", "COPPER"
}

SESSIONS = {}
SESSION_TTL = 45


def parse_review(text):

    count = COUNT.search(text)

    total = None

    if count:
        total = int(
            count.group(1) or count.group(2)
        )

    if total is not None:
        if not 2 <= total <= 21:
            total = None

    headers = list(HEADER.finditer(text))

    legs = {}
    conflicts = set()

    for index, header in enumerate(headers):

        name = " ".join(
            header.group(1).upper().split()
        )

        asset = ALIASES.get(name, name)

        if asset not in ASSETS:
            continue

        end = (
            headers[index + 1].start()
            if index + 1 < len(headers)
            else len(text)
        )

        block = text[header.end():end]

        targets = list(TARGET.finditer(block))

        if len(targets) != 1:
            continue

        target = targets[0]

        strike = target.group(1).replace(",", "")

        try:
            value = Decimal(strike)

            if not value.is_finite() or value <= 0:
                continue

        except Exception:
            continue

        tail = block[target.end():]

        percentages = re.findall(
            r"(?<![A-Za-z0-9.])"
            r"(\d+(?:\.\d+)?)\s*%",
            tail
        )

        percentage = None

        if len(percentages) == 1:

            candidate = float(percentages[0])

            if 0 <= candidate <= 100:
                percentage = candidate

        # Do not silently turn A9% into 49%.
        # Ambiguous OCR remains unverified.

        row = {
            "asset": asset,
            "strike": strike,
            "percentage": percentage,
            "side": "unknown"
        }

        if asset in legs:
            if legs[asset]["strike"] != strike:
                conflicts.add(asset)

        legs[asset] = row

    for asset in conflicts:
        legs.pop(asset, None)

    if not legs:
        return None

    return {
        "total": total,
        "legs": legs,
        "review_only": True,
        "owned_position": False,
        "received": time.time()
    }


def merge_review(chat, result):

    if not result:
        return None

    now = time.time()

    previous = SESSIONS.get(chat)

    changes = []

    merged = dict(result["legs"])

    total = result["total"]

    if previous:

        age = now - previous["received"]

        old = previous["legs"]

        overlap = set(old) & set(merged)

        same_strikes = (
            len(overlap) >= 2
            and all(
                old[asset]["strike"]
                == merged[asset]["strike"]
                for asset in overlap
            )
        )

        same_total = (
            previous["total"] is not None
            and total is not None
            and previous["total"] == total
        )

        if (
            0 <= age <= SESSION_TTL
            and same_strikes
            and same_total
        ):

            for asset in overlap:

                before = old[asset]["percentage"]
                after = merged[asset]["percentage"]

                if before is None or after is None:
                    continue

                changes.append({
                    "asset": asset,
                    "before": before,
                    "after": after,
                    "change": after - before
                })

            candidate = dict(old)
            candidate.update(merged)

            if len(candidate) <= total:
                merged = candidate
            else:
                changes = []

    session = {
        "total": total,
        "legs": merged,
        "changes": changes,
        "received": now,
        "review_only": True,
        "owned_position": False,
        "signal": "UNVERIFIED"
    }

    SESSIONS[chat] = session

    return session


def review_report(session):

    if not session:
        return "UNVERIFIED | Review not recognized"

    legs = session["legs"]
    total = session["total"]

    lines = [
        "DOOM | UNVERIFIED",
        f"Visible picks: {len(legs)}/{total or '?'}"
    ]

    ranked = sorted(
        (
            row for row in legs.values()
            if row["percentage"] is not None
        ),
        key=lambda row: row["percentage"]
    )

    if ranked:

        weakest = ranked[0]

        lines.append(
            f"Weakest displayed pick: "
            f"{weakest['asset']} "
            f"{weakest['percentage']:g}%"
        )

    changes = sorted(
        session["changes"],
        key=lambda row: row["change"]
    )

    if changes and changes[0]["change"] < 0:

        row = changes[0]

        lines.append(
            f"Largest decline: {row['asset']} "
            f"{row['change']:+g} percentage points"
        )

    lines.extend([
        "Review only - ownership unverified.",
        "Directions and expiry unverified.",
        "No automated trades."
    ])

    return "\n".join(lines)


def self_test():

    sample = """
    Combo · 9 picks
    HYPE 15 min
    © Target Price: $59.7485 18% X
    SOL 15 min
    © Target Price: $57.5613 A9% X
    XRP 15 min
    © Target Price: $0.7772 66% X
    """

    result = parse_review(sample)

    assert result["total"] == 9

    assert result["legs"]["HYPE"]["percentage"] == 18

    assert result["legs"]["SOL"]["percentage"] is None

    assert result["legs"]["XRP"]["strike"] == "0.7772"

    assert not result["owned_position"]

    print("DOOM REVIEW SELF TEST PASSED")


if __name__ == "__main__":
    self_test()
