
import re
import subprocess
from pathlib import Path

ASSETS = (
    r"AUD/USD|USD/CAD|USD/MXN|USD/JPY|"
    r"EUR/USD|GBP/USD|XRP|NEAR|HYPE|"
    r"DOGE|BNB|BTC|ETH|SOL|ZEC|"
    r"Gold|Silver|WTI Oil|Brent|"
    r"Natural Gas|Copper|Palladium|"
    r"Platinum|2Y|5Y|10Y|30Y"
)

def analyze_text(text):
    matches = list(re.finditer(
        r"(?im)^\s*(" + ASSETS + r")\b[^\n]*",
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

        odds = [
            int(x) for x in re.findall(
                r"(?<![\d.])(\d{1,3})\s*%",
                block
            )
        ]

        pairs = [
            (a, b)
            for a, b in zip(odds, odds[1:])
            if a + b == 100
            and 0 <= a <= 100
            and 0 <= b <= 100
        ]

        strike = re.search(
            r"(?i)(?:target|price to beat)"
            r"\s*[:\s]*\$?([\d,.]+)",
            block
        )

        rows.append({
            "asset": match.group(1).upper(),
            "strike": (
                strike.group(1)
                if strike else None
            ),
            "odds": (
                pairs[0]
                if len(pairs) == 1 else None
            )
        })

    return rows


def read_image(path):
    path = Path(path)

    if path.stat().st_size > 10_000_000:
        raise ValueError("Image too large")

    result = subprocess.run(
        [
            "tesseract",
            str(path),
            "stdout",
            "--psm", "6"
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True
    )

    return analyze_text(result.stdout)


def report(rows):
    lines = [
        "DOOM | SCREENSHOT INTELLIGENCE",
        "Displayed market odds only.",
        "Not independent forecasts.",
        ""
    ]

    for row in rows:
        pair = row["odds"]
        direction = "UNVERIFIED"

        if pair:
            up, down = pair

            if up > down:
                direction = "UP FAVORED"
            elif down > up:
                direction = "DOWN FAVORED"
            else:
                direction = "NEUTRAL"

            odds = f"UP: {up}% | DOWN: {down}%"
        else:
            odds = "Odds unclear"

        lines.extend([
            f'{row["asset"]} | {direction}',
            odds,
            f'Strike: {row["strike"] or "Unknown"}',
            ""
        ])

    if not rows:
        lines.append(
            "No reliably recognized markets. "
            "Send a clearer single-column screenshot."
        )

    lines.extend([
        "No verified entry quote.",
        "No automated trades."
    ])

    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    print(report(read_image(sys.argv[1])))
