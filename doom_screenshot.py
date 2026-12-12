
import re
import subprocess
from pathlib import Path

VERSION = "DOOM SCREENSHOT V14.1"

ALIASES = {
    "GBPUSD": "GBP/USD",
    "EURUSD": "EUR/USD",
    "AUDUSD": "AUD/USD",
    "NZDUSD": "NZD/USD",
    "USDCAD": "USD/CAD",
    "USDJPY": "USD/JPY",
    "USDMXN": "USD/MXN",
    "USDCHF": "USD/CHF",
    "GLD": "GOLD",
    "SLV": "SILVER",
    "NATURALGAS": "NATURAL GAS"
}

ASSETS = (
    r"GBP\s*/?\s*USD|EUR\s*/?\s*USD|"
    r"AUD\s*/?\s*USD|NZD\s*/?\s*USD|"
    r"USD\s*/?\s*CAD|USD\s*/?\s*JPY|"
    r"USD\s*/?\s*MXN|USD\s*/?\s*CHF|"
    r"BTC|ETH|SOL|XRP|DOGE|BNB|"
    r"NEAR|HYPE|ZEC|ADA|AVAX|LTC|"
    r"GOLD|GLD|SILVER|SLV|WTI|BRENT|"
    r"NATURAL\s+GAS|COPPER|"
    r"PLATINUM|PALLADIUM|2Y|5Y|10Y|30Y"
)

NUMBER = r"\$?\s*\d[\d,]*\.\d+"

def normalize_asset(value):
    key = re.sub(r"[\s/]", "", value.upper())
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
    return float(re.sub(r"[$,\s]", "", value))

def extract_prices(block):
    header = re.split(
        r"(?im)^\s*TARGET\s*$|"
        r"\b(?:UP|DOWN)\s*[·:|.\-]*"
        r"\s*\d+(?:\.\d+)?\s*%",
        block,
        maxsplit=1
    )[0]

    label = re.search(
        r"(?i)\b(?:price to beat|target)\b",
        header
    )

    if not label:
        return None, None

    tail = header[label.end():]

    now = re.search(r"(?i)\bNow\b", tail)

    if now:
        before = tail[:now.start()]
        after = tail[now.end():]

        left = re.findall(NUMBER, before)

        lines = after.splitlines()
        below = "\n".join(lines[1:])

        values = re.findall(NUMBER, below)

        if len(left) == 1 and len(values) >= 1:
            return number(left[0]), number(values[0])

        if not left and len(values) >= 2:
            return number(values[0]), number(values[1])

        if len(left) == 1:
            return number(left[0]), None

        return None, None

    match = re.match(
        r"\s*[:\s]*(" + NUMBER + r")",
        tail
    )

    if match:
        return number(match.group(1)), None

    return None, None

def analyze_text(text):
    text = clean_text(text)

    headings = list(re.finditer(
        r"(?i)\b(" + ASSETS + r")"
        r"\s*(?:15\s*min(?:utes?)?"
        r"|up\s+or\s+down)",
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

        asset = normalize_asset(match.group(1))

        ups = re.findall(
            r"(?i)\bUP\s*[·:|.\-]*"
            r"\s*(\d{1,3}(?:\.\d+)?)\s*%",
            block
        )

        downs = re.findall(
            r"(?i)\bDOWN\s*[·:|.\-]*"
            r"\s*(\d{1,3}(?:\.\d+)?)\s*%",
            block
        )

        if len(ups) != 1 or len(downs) != 1:
            continue

        up = float(ups[0])
        down = float(downs[0])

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

        countdown = re.match(
            r"\s*(\d{1,2}):([0-5]\d)"
            r"(?!\s*(?:AM|PM))",
            block,
            re.I
        )

        seconds = None

        if countdown:
            value = (
                int(countdown.group(1)) * 60
                + int(countdown.group(2))
            )
            if 0 <= value <= 900:
                seconds = value

        strike, current = extract_prices(block)

        rows.append({
            "asset": asset,
            "up": up,
            "down": down,
            "strike": strike,
            "current": current,
            "expiry": (
                expiry.group(1)
                if expiry else None
            ),
            "countdown": seconds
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

            rows = analyze_text(result.stdout)

            for row in rows:
                candidates.setdefault(
                    row["asset"], []
                ).append(row)

        except Exception as exc:
            print(
                VERSION,
                "OCR error:",
                type(exc).__name__,
                flush=True
            )

    output = []

    for asset, rows in candidates.items():
        odds = {
            (r["up"], r["down"])
            for r in rows
        }

        if len(odds) != 1:
            continue

        best = dict(rows[0])

        for field in (
            "strike",
            "current",
            "expiry",
            "countdown"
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
        VERSION,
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
            f"Market UP: {up:g}%",
            f"Market DOWN: {down:g}%",
            f"Strike: {format_price(strike)}",
            f"Price: {format_price(current)}",
            f'Expiry: {row["expiry"] or "Unknown"}'
        ])

        seconds = row.get("countdown")

        if seconds is not None:
            lines.append(
                f"Screenshot countdown: "
                f"{seconds // 60}:"
                f"{seconds % 60:02d}"
            )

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

def self_test():
    sample = """
ETH 15 min 5:50
6:00 PM ET target Now -$1.61
$1,469.37 $1,467.76
TARGET
Up · 9.1%
Down · 90.9%
"""

    rows = analyze_text(sample)

    assert len(rows) == 1
    assert rows[0]["asset"] == "ETH"
    assert rows[0]["strike"] == 1469.37
    assert rows[0]["current"] == 1467.76
    assert rows[0]["up"] == 9.1
    assert rows[0]["down"] == 90.9
    assert rows[0]["countdown"] == 350

    print(VERSION, "SELF TEST PASSED")

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2 or sys.argv[1] == "--test":
        self_test()
    else:
        print(report(read_image(sys.argv[1])))
