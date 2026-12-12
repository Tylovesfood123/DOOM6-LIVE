FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV OMP_NUM_THREADS=2
ENV OPENBLAS_NUM_THREADS=2
ENV HF_HOME=/app/models

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng \
    libglib2.0-0 libgl1 libgomp1 && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    torch==2.6.0 \
    torchvision==0.21.0 \
    --index-url https://download.pytorch.org/whl/cpu

RUN pip install --no-cache-dir \
    transformers==4.51.3 \
    Pillow==11.3.0 \
    numpy==1.26.4 \
    opencv-python-headless==4.10.0.84 \
    rapidocr-onnxruntime==1.4.4 \
    onnxruntime==1.20.1

COPY doom.py /app/doom.py
COPY doom_screenshot.py /app/doom_screenshot.py
COPY doom_review.py /app/doom_review.py
COPY doom_review_ocr.py /app/doom_review_ocr.py
COPY doom_ai_test.py /app/doom_ai_test.py

COPY .github/workflows/blank.yml /app/.github/workflows/blank.yml

RUN python /app/doom_review.py
RUN python /app/doom_review_ocr.py --self-test

CMD ["sh", "-c", "if [ \"$DOOM_SHADOW_MODE\" = \"1\" ]; then timeout 300 python -u doom_ai_test.py || echo 'DOOM AI TEST FAILED'; fi; exec python -u doom.py"]
