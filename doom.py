
import urllib.request
import tempfile
from pathlib import Path
from doom_screenshot import read_image, report

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "bc6e614a4a7106b0fdbdb527b87d418aa5d28e4e"


def screenshot_handler(message):
    try:
        send("DOOM | Analyzing screenshot...")

        photo = message["photo"][-1]

        if photo.get("file_size", 0) > 10000000:
            send("Screenshot too large.")
            return

        info = telegram("getFile", {
            "file_id": photo["file_id"]
        })

        url = (
            "https://api.telegram.org/file/bot"
            + TOKEN + "/" + info["file_path"]
        )

        with urllib.request.urlopen(
            url, timeout=25
        ) as response:
            data = response.read(10000001)

        if len(data) > 10000000:
            send("Screenshot too large.")
            return

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "market.jpg"
            path.write_bytes(data)
            rows = read_image(path)

        send(report(rows))

    except Exception:
        send(
            "DOOM | Screenshot analysis failed. "
            "Try a clear single-column screenshot."
        )


def install_photo_hook(code, filename, mode):
    old = 'handle(message.get("text", ""))'

    new = (
        'if message.get("photo"):\n'
        '                        screenshot_handler(message)\n'
        '                    else:\n'
        '                        handle(message.get("text", ""))'
    )

    if isinstance(code, str) and old in code:
        if code.count(old) != 1:
            raise RuntimeError("Photo hook mismatch")

        code = code.replace(old, new, 1)
        print("DOOM photo hook installed", flush=True)

    return original_compile(code, filename, mode)


original_compile = compile

with urllib.request.urlopen(
    BASE + PIN + "/doom.py",
    timeout=45
) as response:
    source = response.read().decode("utf-8")

compile = install_photo_hook

exec(
    original_compile(source, __file__, "exec"),
    globals()
)
