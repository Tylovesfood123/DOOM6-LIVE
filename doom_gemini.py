
import os
import io
import json
import base64
import urllib.request
import urllib.error

from PIL import Image

VERSION = "DOOM GEMINI VISION"

MODEL = os.getenv(
    "DOOM_GEMINI_MODEL",
    "gemini-2.5-flash"
)


def gemini_vision(path, prompt):

    key = os.getenv("GEMINI_API_KEY")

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
                "parts": [
                    {"text": prompt},
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": encoded
                        }
                    }
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "maxOutputTokens": 4096
        }
    }

    url = (
        "https://generativelanguage.googleapis.com"
        "/v1beta/models/"
        + MODEL
        + ":generateContent"
    )

    request = urllib.request.Request(
        url,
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
            return None

        parts = candidate.get(
            "content", {}
        ).get("parts", [])

        output = "".join(
            part.get("text", "")
            for part in parts
            if not part.get("thought", False)
        )

        data = json.loads(output)

        if not isinstance(data, dict):
            return None

        print(
            VERSION,
            "VISION RESPONSE RECEIVED",
            flush=True
        )

        return data

    except urllib.error.HTTPError as exc:

        print(
            VERSION,
            "HTTP ERROR",
            exc.code,
            flush=True
        )

    except Exception as exc:

        print(
            VERSION,
            "ERROR",
            type(exc).__name__,
            flush=True
        )

    return None
