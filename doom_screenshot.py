
import re
import subprocess
from pathlib import Path

ALIASES = {
    "GBPUSD": "GBP/USD",
    "EURUSD": "EUR/USD",
    "AUDUSD": "AUD/USD",
    "NZDUSD": "NZD/USD",
    "USDCAD": "USD/CAD",
    "USDJPY": "USD/JPY",
    "USDMXN": "USD/MXN",
    "USDCHF": "USD/CHF",
    "BTC": "BTC",
    "ETH": "ETH",
    "SOL": "SOL",
    "XRP": "XRP",
    "DOGE": "DOGE",
    "BNB": "BNB",
    "NEAR": "NEAR",
    "HYPE": "HYPE",
    "ZEC": "ZEC",
    "GLD": "GOLD",
    "GOLD": "GOLD",
    "SILVER": "SILVER",
    "SLV": "SILVER",
    "WTI": "WTI",
    "BRENT": "BRENT",
    "NATURALGAS": "NATURAL GAS",
    "COPPER": "COPPER",
    "PLATINUM": "PLATINUM",
    "PALLADIUM": "PALLADIUM",
    "2Y": "2Y",
    "5Y": "5Y",
    "10Y": "10Y",
    "30Y": "30Y"
}

ASSETS = (
    r"GBP\s*/?\s*USD|EUR\s*/?\s*USD|"
    r"AUD\s*/?\s*USD|NZD\s*/?\s*USD|"
    r"USD\s*/?\s*CAD|USD\s*/?\s*JPY|"
    r"USD\s*/?\s*MXN|USD\s*/?\s*CHF|"
    r"BTC|ETH|SOL|XRP|DOGE|BNB|"
    r"NEAR|HYPE|ZEC|GOLD|GLD|"
    r"SILVER|SLV|WTI|BRENT|"
    r"NATURAL\s+GAS|COPPER|"
    r"PLATINUM|PALLADIUM|"
    r"2Y|5Y|10Y|30Y"
)

NUMBER = r"\$?\s*\d[\d,]*\.\d+"


def normalize_asset(value):
    key = re.sub(
        r"[\s/]", "", value.upper()
    )
    return ALIASES.get(key, key)


def clean_text(text):
    return (
        text.replace("％", "%")
        .replace("−", "-")
        .replace("•", "·")
        .replace("—", "-")
        .replace("–", "-")
    )


def number(value):
    return float(
        re.sub(r"[$,\s]", "", value)
    )


def extract_prices(block):
    strike = None
    current = None

    header = re.search(
        r"(?i)\b\d{1,2}:\d{2}\s*"
        r"(?:AM|PM)\s*(?:ET|EST|EDT)"
        r"\s*(?:target)?[^\n]*"
        r"\bNow\b[^\n]*\n"
        r"\s*(" + NUMBER + r")"
        r"\s+(" + NUMBER + r")",
        block
    )

    if header:
        return (
            number(header.group(1)),
            number(header.group(2))
        )

    target = re.search(
        r"(?i)(?:price to beat|target)"
        r"\s*[:\s]*(" + NUMBER + r")",
        block
    )

    if target:
        strike = number(target.group(1))

    return strike, current


def analyze_text(text):
    text = clean_text(text)

    # Prefer actual market titles.
    # Ignore unrelated navigation tabs.

    headings = list(re.finditer(
        r"(?i)\b(" + ASSETS + r")"
        r"\s*(?:"
        r"15\s*min(?:utes?)?"
        r"|up\s+or\s+down"
        r")",
        text
    ))

    rows = []

    for i, match in enumerate(headings):
        end = (
            headings[i + 1].start()
            if i + 1 < len(headings)
            else len(text)
        )

        block = text[match.end():end]

        asset = normalize_asset(
            match.group(1)
        )

        ups = re.findall(
            r"(?i)\bUP\s*[·:|.\-]*"
            r"\s*(\d{1,3})\s*%",
            block
        )

        downs = re.findall(
            r"(?i)\bDOWN\s*[·:|.\-]*"
            r"\s*(\d{1,3})\s*%",
            block
        )

        if len(ups) != 1 or len(downs) != 1:
            continue

        up = int(ups[0])
        down = int(downs[0])

        if not (
            0 <= up <= 100
            and 0 <= down <= 100
        ):
            continue

        if abs(up + down - 100) > 2:
            continue

        expiry = re.search(
            r"\b(\d{1,2}:\d{2}\s*"
            r"(?:AM|PM)\s*"
            r"(?:ET|EST|EDT)?)\b",
            block,
            re.I
        )

        strike, current = extract_prices(
            block
        )

        rows.append({
            "asset": asset,
            "up": up,
            "down": down,
            "strike": strike,
            "current": current,
            "expiry": (
                expiry.group(1)
                if expiry else None
            )
        })

    return rows


def read_image(path):
    path = Path(path)

    if path.stat().st_size > 10000000:
        raise ValueError("Image too large")

    candidates = {}

    for mode in ("6", "11", "3"):
        try:
            result = subprocess.run(
                [
                    "tesseract",
                    str(path),
                    "stdout",
                    "--dpi", "300",
                    "--psm", mode
                ],
                capture_output=True,
                text=True,
                timeout=20,
                check=True
            )

            rows = analyze_text(
                result.stdout
            )

            for row in rows:
                asset = row["asset"]

                candidates.setdefault(
                    asset, []
                ).append(row)

        except Exception:
            continue

    output = []

    for asset, rows in candidates.items():

        odds = {
            (r["up"], r["down"])
            for r in rows
        }

        # Reject conflicting OCR readings.

        if len(odds) != 1:
            continue

        best = dict(rows[0])

        for field in (
            "strike", "current", "expiry"
        ):
            values = {
                r[field] for r in rows
                if r[field] is not None
            }

            best[field] = (
                next(iter(values))
                if len(values) == 1
                else None
            )

        output.append(best)

    return output


def format_price(value):
    if value is None:
        return "Unverified"

    return f"{value:.10g}"


def report(rows):
    lines = [
        "DOOM | SCREENSHOT V3",
        "Screenshot market intelligence",
        "Displayed odds, not live forecasts.",
        ""
    ]

    for row in rows:
        up = row["up"]
        down = row["down"]

        strike = row["strike"]
        current = row["current"]

        if up > down:
            direction = "UP FAVORED"
        elif down > up:
            direction = "DOWN FAVORED"
        else:
            direction = "NEUTRAL"

        lines.extend([
            f'{row["asset"]} | {direction}',
            f"Market UP: {up}%",
            f"Market DOWN: {down}%",
            f"Strike: {format_price(strike)}",
            f"Price: {format_price(current)}",
            f'Expiry: {row["expiry"] or "Unknown"}'
        ])

        if strike is not None and current is not None:
            difference = current - strike

            lines.append(
                f"Distance: {difference:+.8g}"
            )

            if difference > 0:
                lines.append("Above strike")
            elif difference < 0:
                lines.append("Below strike")
            else:
                lines.append("At strike")

        else:
            lines.append(
                "Strike comparison unavailable"
            )

        lines.extend([
            "Independent forecast: Unverified",
            "Pattern: Not evaluated",
            ""
        ])

    if not rows:
        lines.extend([
            "Market recognition unsuccessful.",
            "Send one original market screenshot.",
            ""
        ])

    lines.extend([
        "Screenshot freshness: Unverified.",
        "Live entry quote: Unverified.",
        "Use /updown for independent forecasts.",
        "No automated trades."
    ])

    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    print(report(read_image(sys.argv[1])))
