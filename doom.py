
import urllib.request

URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    "bc6e614a4a7106b0fdbdb527b87d418aa5d28e4e/"
    "doom.py"
)

with urllib.request.urlopen(
    URL, timeout=45
) as response:
    launcher = response.read().decode("utf-8")

ALL_MARKETS = r'''

def all_market_report():
    ledger = load(
        DATA / "v7_forecast_log.json"
    )

    latest = {}

    for p in ledger.values():
        if not isinstance(p, dict):
            continue

        if p.get("model") != "V10":
            continue

        asset = p.get("asset")

        if not asset:
            continue

        if p.get("timestamp", 0) > latest.get(
            asset, {}
        ).get("timestamp", 0):
            latest[asset] = p

    groups = {
        "CRYPTO": [
            "BTC", "ETH", "SOL", "XRP",
            "DOGE", "HYPE", "BNB", "ADA",
            "AVAX", "LINK", "LTC", "NEAR",
            "ZEC", "SUI", "BCH", "DOT"
        ],
        "FOREX": [
            "EURUSD", "GBPUSD", "USDJPY",
            "USDCAD", "AUDUSD", "USDMXN"
        ],
        "METALS": [
            "GOLD", "SILVER", "COPPER",
            "PLATINUM", "PALLADIUM"
        ],
        "ENERGY": [
            "WTI", "BRENT", "NATGAS"
        ]
    }

    known = {
        asset
        for assets in groups.values()
        for asset in assets
    }

    groups["OTHER"] = sorted(
        set(latest) - known
    )

    lines = [
        VERSION + " | ALL MARKET FORECASTS",
        now(),
        "15-minute directional model"
    ]

    fresh = 0

    for group, assets in groups.items():
        if not assets:
            continue

        lines.append("\n" + group)

        for asset in assets:
            p = latest.get(asset, {})
            age = time.time() - p.get(
                "timestamp", 0
            )

            if not 0 <= age <= 120:
                lines.append(
                    asset + " | NO FRESH DATA"
                )
                continue

            up = float(p["up"])
            down = float(p["down"])

            if max(up, down) < 0.55:
                direction = "NEUTRAL"
            elif up > down:
                direction = "UP"
            else:
                direction = "DOWN"

            strength = max(up, down)

            if strength >= 0.72:
                label = "STRONG"
            elif strength >= 0.60:
                label = "MODERATE"
            else:
                label = "WEAK"

            lines.append(
                f"{asset} | {direction} | {label}\n"
                f"UP {up:.0%} / DOWN {down:.0%}\n"
                f"Ref: {p['price']:.8g} | Age: {int(age)}s"
            )

            fresh += 1

    lines.extend([
        "",
        f"Fresh forecasts: {fresh}",
        "Experimental model scores.",
        "Not settlement probabilities.",
        "No verified entry quotes.",
        "No automated trades."
    ])

    return "\n".join(lines)


def send_all_markets():
    report = all_market_report()
    chunk = ""

    for line in report.splitlines():
        if len(chunk) + len(line) > 3500:
            send(chunk)
            chunk = ""

        chunk += line + "\n"

    if chunk.strip():
        send(chunk)

'''

PATCH = (
    "\nALL_MARKETS = "
    + repr(ALL_MARKETS)
    + "\n"
)

PATCH += r'''

replace_once(
    'VERSION = "DOOM V10.3"',
    'VERSION = "DOOM V10.5"'
)

replace_once(
    "def handle(text):",
    ALL_MARKETS + "\ndef handle(text):"
)

replace_once(
    '    if command == "/accuracy":',
    '''    if command in (
        "/all", "/updown", "/predict"
    ):
        send_all_markets()
        return

    if command == "/accuracy":'''
)

replace_once(
    "    elapsed = time.monotonic() - started",
    """    if success and not SHADOW:
        try:
            send_all_markets()
        except Exception:
            print(
                "All-market delivery failed",
                flush=True
            )

    elapsed = time.monotonic() - started"""
)

'''

marker = 'marker = "program = compile("'

if launcher.count(marker) != 1:
    raise RuntimeError(
        "V10.5 launcher boundary missing"
    )

launcher = launcher.replace(
    marker,
    "PATCH += " + repr(PATCH) + "\n\n" + marker,
    1
)

program = compile(
    launcher,
    __file__,
    "exec"
)

print(
    "DOOM V10.5 launcher checks passed",
    flush=True
)

exec(program, globals())
