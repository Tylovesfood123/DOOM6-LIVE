FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir Pillow==11.3.0

COPY doom.py /app/doom.py
COPY doom_screenshot.py /app/doom_screenshot.py
COPY doom_review.py /app/doom_review.py
COPY doom_review_ocr.py /app/doom_review_ocr.py
COPY doom_gemini.py /app/doom_gemini.py

COPY .github/workflows/blank.yml /app/.github/workflows/blank.yml

RUN python /app/doom_review.py

ENV PYTHONUNBUFFERED=1

CMD ["python", "-u", "doom.py"]
