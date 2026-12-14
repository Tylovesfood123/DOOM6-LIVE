
import time
import doom_v13 as d
import doom_v14 as intelligence
import doom_flow as flow

d.VERSION = "DOOM V14.1 ORDER FLOW"

d.notify(
    "DOOM V14.1 ONLINE\n"
    "Market intelligence enabled.\n"
    "Large-trade monitoring enabled.\n"
    "Order book monitoring enabled.\n"
    "Settlement tracking enabled.\n"
    "Paper testing only."
)

while True:
    started = time.monotonic()

    try:
        intelligence.scan()
    except Exception as exc:
        print("INTELLIGENCE:", type(exc).__name__)

    try:
        flow.scan_flow()
    except Exception as exc:
        print("ORDER FLOW:", type(exc).__name__)

    elapsed = time.monotonic() - started
    time.sleep(max(1, d.INTERVAL - elapsed))
