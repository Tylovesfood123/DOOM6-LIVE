
import os
import sys
import time
import resource

os.environ["OMP_NUM_THREADS"] = "2"

import torch

from PIL import Image, ImageDraw
from transformers import (
    AutoProcessor,
    AutoModelForVision2Seq
)

MODEL = "HuggingFaceTB/SmolVLM-256M-Instruct"

torch.set_num_threads(2)


def log(*args):
    print("DOOM AI TEST", *args, flush=True)


def memory_mb():
    return round(
        resource.getrusage(
            resource.RUSAGE_SELF
        ).ru_maxrss / 1024,
        2
    )


def main():

    if os.getenv("DOOM_SHADOW_MODE") != "1":
        log("BLOCKED: SHADOW ONLY")
        return

    started = time.monotonic()

    log("LOADING", MODEL)

    processor = AutoProcessor.from_pretrained(
        MODEL
    )

    model = AutoModelForVision2Seq.from_pretrained(
        MODEL,
        torch_dtype=torch.bfloat16,
        low_cpu_mem_usage=True
    ).eval()

    log("MODEL READY")
    log("PEAK RAM MB", memory_mb())

    if len(sys.argv) > 1:

        image = Image.open(
            sys.argv[1]
        ).convert("RGB")

    else:

        image = Image.new(
            "RGB",
            (480, 240),
            "white"
        )

        draw = ImageDraw.Draw(image)

        draw.text(
            (20, 30),
            "BTC 15 min",
            fill="black"
        )

        draw.text(
            (20, 70),
            "Target Price: $47000.00",
            fill="black"
        )

        draw.text(
            (20, 110),
            "Yes 65%",
            fill="black"
        )

    image.thumbnail((512, 512))

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image"},
                {
                    "type": "text",
                    "text": (
                        "Read the visible market name, "
                        "target price and percentage. "
                        "Do not guess missing values."
                    )
                }
            ]
        }
    ]

    prompt = processor.apply_chat_template(
        messages,
        add_generation_prompt=True
    )

    inputs = processor(
        text=prompt,
        images=[image],
        return_tensors="pt"
    )

    inputs["pixel_values"] = (
        inputs["pixel_values"].to(
            torch.bfloat16
        )
    )

    inference_start = time.monotonic()

    with torch.inference_mode():

        output = model.generate(
            **inputs,
            max_new_tokens=64,
            do_sample=False
        )

    generated = output[
        :,
        inputs["input_ids"].shape[1]:
    ]

    answer = processor.batch_decode(
        generated,
        skip_special_tokens=True
    )[0]

    log("RESULT", answer)
    log(
        "INFERENCE SECONDS",
        round(
            time.monotonic() - inference_start,
            2
        )
    )
    log("PEAK RAM MB", memory_mb())
    log(
        "TOTAL SECONDS",
        round(time.monotonic() - started, 2)
    )
    log("INFERENCE COMPLETED")


if __name__ == "__main__":
    main()
