
import os
import io
import re
import json
import base64
import urllib.request
import urllib.error

from PIL import Image

VERSION = "DOOM GEMINI V2"

MODEL = os.getenv(
    "DOOM_GEMINI_MODEL",
    "gemini-3.5-flash-lite"
)

BASE = (
    "https://generativelanguage.googleapis.com"
    "/v1beta/"
)


def log_error(exc, key):

    try:
        data = json.loads(
            exc.read().decode("utf-8")
        )

        error = data.get("error", {})

        message = str(
            error.get("message", "")
        ).replace(key, "[REDACTED]")

        message = re.sub(
            r"AIza[\w-]+",
            "[REDACTED]",
            message
        )

        print(
            VERSION,
            "HTTP ERROR",
            exc.code,
            error.get("status"),
            message[:500],
            flush=True
        )

    except Exception:

        print(
            VERSION,
            "HTTP ERROR",
            exc.code,
            flush=True
        )


def list_models(key):

    request = urllib.request.Request(
        BASE + "models?pageSize=100",
        headers={
            "x-goog-api-key": key
        }
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=10
        ) as response:

            data = json.load(response)

        models = [
            item["name"]
            for item in data.get("models", [])
            if "generateContent" in
            item.get(
                "supportedGenerationMethods",
                []
            )
        ]

        print(
            VERSION,
            "AVAILABLE MODELS",
            json.dumps(models),
            flush=True
        )

    except Exception as exc:

        print(
            VERSION,
            "MODEL LIST ERROR",
            type(exc).__name__,
            flush=True
        )


def gemini_vision(path, prompt):

    key = os.getenv("GEMINI_API_KEY", "").strip()

    if not key:

        print(
            VERSION,
            "KEY MISSING",
            flush=True
        )

        return None

    with Image.open(path) as image:

        image = image.convert("RGB")
        image.thumbnail((1800, 2400))

        buffer = io.BytesIO()

        image.save(
            buffer,
            format="JPEG",
            quality=95
        )

    encoded = base64.b64encode(
        buffer.getvalue()
    ).decode("ascii")

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": prompt
                    },
                    {
                        "inlineData": {
                            "mimeType": "image/jpeg",
                            "data": encoded
                        }
                    }
                ]
            }
        ]
    }

    model = MODEL.strip()

    if model.startswith("models/"):
        model = model[7:]

    if not re.fullmatch(
        r"[A-Za-z0-9._-]+",
        model
    ):
        return None

    request = urllib.request.Request(
        BASE + "models/" + model
        + ":generateContent",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": key
        },
        method="POST"
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=30
        ) as response:

            result = json.load(response)

        candidates = result.get(
            "candidates", []
        )

        if not candidates:
            return None

        candidate = candidates[0]

        if candidate.get("finishReason") != "STOP":

            print(
                VERSION,
                "INCOMPLETE RESPONSE",
                candidate.get("finishReason"),
                flush=True
            )

            return None

        parts = candidate.get(
            "content", {}
        ).get("parts", [])

        output = "".join(
            part.get("text", "")
            for part in parts
            if not part.get("thought", False)
        ).strip()

        output = re.sub(
            r"^```(?:json)?\s*",
            "",
            output,
            flags=re.I
        )

        output = re.sub(
            r"\s*```$",
            "",
            output
        )

        data = json.loads(output)

        if not isinstance(data, dict):
            return None

        print(
            VERSION,
            "VISION SUCCESS",
            model,
            flush=True
        )

        return data

    except urllib.error.HTTPError as exc:

        log_error(exc, key)

        if exc.code in (400, 404):
            list_models(key)

    except Exception as exc:

        print(
            VERSION,
            "ERROR",
            type(exc).__name__,
            flush=True
        )

    return None
