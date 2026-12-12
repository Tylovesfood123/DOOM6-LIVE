FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng && \
    rm -rf /var/lib/apt/lists/*

COPY doom.py /app/doom.py
COPY doom_screenshot.py /app/doom_screenshot.py
COPY doom_guardian.py /app/doom_guardian.py
COPY doom_history.py /app/doom_history.py

COPY .github/workflows/blank.yml /app/.github/workflows/blank.yml

ENV PYTHONUNBUFFERED=1

CMD ["python", "-u", "doom.py"]
