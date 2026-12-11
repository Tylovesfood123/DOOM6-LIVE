
import re
import subprocess
from pathlib import Path

ASSETS = (
    r"AUD/USD|USD/CAD|USD/MXN|USD/JPY|"
    r"EUR/USD|GBP/USD|BTC|ETH|SOL|XRP|"
    r"DOGE|BNB|NEAR|HYPE|ZEC|"
    r"Gold|GLD|Silver|WTI|Brent|"
    r"Natural Gas|Copper|Palladium|"
    r"Platinum|2Y|5Y|10Y|30Y"
)


def analyze_text(text):
    text = text.replace("％", "%")
    matches = list(re.finditer(
        r"(?i)\b(" + ASSETS + r")\b",
        text
    ))

    rows = []

    for i, match in enumerate(matches):
        end = (
            matches[i + 1].start()
            if i + 1 < len(matches)
            else len(text)
        )

        block = text[match.end():end]
        asset = match.group(1).upper()

        up = re.findall(
            r"(?i)\bUP\s*[:|]?\s*(\d{1,3})\s*%",
            block
        )

        down = re.findall(
            r"(?i)\bDOWN\s*[:|]?\s*(\d{1,3})\s*%",
            block
        )

        if len(up) != 1 or len(down) != 1:
            continue

        u, d = int(up[0]), int(down[0])

        if not (0 <= u <= 100 and 0 <= d <= 100):
            continue

        if abs(u + d - 100) > 2:
            continue

        strike = re.search(
            r"(?i)(?:price to beat|target)"
            r"\s*[:\s]*\$?([\d,.]+)",
            block
        )

        expiry = re.search(
            r"\b(\d{1,2}:\d{2}\s*(?:AM|PM)"
            r"\s*(?:ET|EST|EDT)?)\b",
            block,
            re.I
        )

        rows.append({
            "asset": asset,
            "up": u,
            "down": d,
            "strike": (
                strike.group(1) if strike else None
            ),
            "expiry": (
                expiry.group(1) if expiry else None
            )
        })

    return rows


def read_image(path):
    path = Path(path)

    if path.stat().st_size > 10000000:
        raise ValueError("Image too large")

    results = {}

    for mode, dpi in [
        ("11", "300"),
        ("6", "300"),
        ("3", "300")
    ]:
        try:
            result = subprocess.run(
                [
                    "tesseract",
                    str(path),
                    "stdout",
                    "--dpi", dpi,
                    "--psm", mode
                ],
                capture_output=True,
                text=True,
                timeout=20,
                check=True
            )

            for row in analyze_text(result.stdout):
                asset = row["asset"]
                key = (row["up"], row["down"])

                results.setdefault(asset, {})
                results[asset][key] = row

        except Exception:
            continue

    verified = []

    for asset, candidates in results.items():
        if len(candidates) == 1:
            verified.append(
                next(iter(candidates.values()))
            )

    return verified


def report(rows):
    lines = [
        "DOOM | SCREENSHOT V2",
        "Displayed market odds only.",
        ""
    ]

    for row in rows:
        up = row["up"]
        down = row["down"]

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
            f'Strike: {row["strike"] or "Unverified"}',
            f'Expiry: {row["expiry"] or "Unverified"}',
            ""
        ])

    if not rows:
        lines.extend([
            "Market recognition unsuccessful.",
            "Send the original Kalshi screenshot",
            "or crop to one complete market card.",
            ""
        ])

    lines.extend([
        "Independent forecast: Not verified.",
        "Live entry quote: Not verified.",
        "Use /updown for independent forecasts.",
        "No automated trades."
    ])

    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    print(report(read_image(sys.argv[1])))
