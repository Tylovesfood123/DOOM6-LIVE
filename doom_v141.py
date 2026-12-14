
import time
import doom_v13 as d
import doom_v14 as intelligence

d.VERSION = "DOOM V14.3 SMART FILTER"

original_notify = d.notify


def filtered_notify(message):
    if "UNIFIED SIGNAL" in message:
        original_notify(message)
    else:
        print(message, flush=True)


d.notify = filtered_notify

original_notify(
    "DOOM V14.3 ONLINE\n\n"
    "Smart alert filtering enabled.\n"
    "Order flow monitoring enabled.\n"
    "Qualified paper signals only.\n"
    "Performance tracking enabled.\n"
    "No automatic trades."
)

while True:
    started = time.monotonic()

    try:
        intelligence.scan()
    except Exception as exc:
        print(
            "SCANNER ERROR:",
            type(exc).__name__,
            flush=True
        )

    elapsed = time.monotonic() - started
    time.sleep(max(1, d.INTERVAL - elapsed))
