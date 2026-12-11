
    if command == "/accuracy":
        send(accuracy())
        return

    if command in ("/updown", "/predict"):
        ledger = load(
            DATA / "v7_forecast_log.json"
        )

        latest = {}

        for p in ledger.values():
            if not isinstance(p, dict):
                continue

            if p.get("model") != "V10":
                continue

            age = time.time() - p.get("timestamp", 0)

            if not 0 <= age <= 120:
                continue

            asset = p["asset"]

            if p["timestamp"] > latest.get(
                asset, {}
            ).get("timestamp", 0):
                latest[asset] = p

        ranked = sorted(
            latest.values(),
            key=lambda p: p["confidence"],
            reverse=True
        )[:5]

        lines = ["DOOM V10.1 | FRESH FORECASTS"]

        for p in ranked:
            lines.append(
                f"{p['asset']} | {p['direction']}\n"
                f"UP: {p['up']:.0%}\n"
                f"DOWN: {p['down']:.0%}\n"
                f"Reference: {p['price']:.8g}\n"
                f"Feed: {p['source']}\n"
                f"Age: {int(time.time()-p['timestamp'])}s"
            )

        if not ranked:
            lines.append(
                "No fresh directional forecasts available.\n"
                "Scanner continues in background."
            )

        lines.append(
            "Experimental model.\n"
            "Not settlement probabilities.\n"
            "No verified entry quote.\n"
            "No automated trades."
        )

        send("\n\n".join(lines))
        return
