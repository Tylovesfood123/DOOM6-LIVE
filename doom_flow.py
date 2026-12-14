
import time
import statistics
from collections import defaultdict, deque
import doom_v13 as d

seen = set()
sizes = defaultdict(lambda: deque(maxlen=100))
last_alert = {}
books = {}
last_scan = 0


def levels(data, side):
    rows = data.get(side + "_dollars")
    if rows is None:
        rows = data.get(side, [])
    return sum(float(row[1]) for row in rows)


def scan_flow():
    global last_scan

    now = time.time()

    if now - last_scan < 30:
        return

    last_scan = now

    for market in d.markets:
        ticker = market["ticker"]
        asset = market["_asset"]

        if not 30 < d.seconds_left(market) < 900:
            continue

        try:
            response = d.request(
                f"{d.KALSHI}/markets/{ticker}/orderbook"
            )

            book = response.get(
                "orderbook_fp",
                response.get("orderbook", {})
            )

            yes = levels(book, "yes")
            no = levels(book, "no")
            total = yes + no

            imbalance = (
                (yes - no) / total if total else 0
            )

            books[ticker] = imbalance

            response = d.request(
                f"{d.KALSHI}/markets/trades"
                f"?ticker={ticker}&limit=50"
            )

            trades = response.get("trades", [])
            new_volume = 0
            large_trades = []

            for trade in reversed(trades):
                trade_id = trade.get("trade_id")

                if not trade_id or trade_id in seen:
                    continue

                seen.add(trade_id)

                size = float(
                    trade.get("count_fp")
                    or trade.get("count")
                    or 0
                )

                baseline = sizes[asset]

                if len(baseline) >= 20:
                    threshold = max(
                        100,
                        statistics.median(baseline) * 5
                    )

                    if size >= threshold:
                        large_trades.append(size)

                baseline.append(size)
                new_volume += size

            if (
                large_trades
                and now - last_alert.get(ticker, 0) > 120
            ):
                d.notify(
                    "DOOM V14.1 ORDER FLOW\n\n"
                    f"Asset: {asset}\n"
                    f"Large trades: {len(large_trades)}\n"
                    f"Largest: {max(large_trades):.0f} contracts\n"
                    f"Observed volume: {new_volume:.0f}\n"
                    f"YES bid depth: {yes:.0f}\n"
                    f"NO bid depth: {no:.0f}\n"
                    f"Book imbalance: {imbalance:+.1%}\n"
                    f"Market: {ticker}\n\n"
                    "Activity alert only.\n"
                    "Direction not confirmed."
                )

                last_alert[ticker] = now

        except Exception as exc:
            print(
                f"FLOW {asset}: {type(exc).__name__}",
                flush=True
            )

    if len(seen) > 50000:
        seen.clear()

    print(
        f"V14.1 FLOW | Books: {len(books)}",
        flush=True
    )
