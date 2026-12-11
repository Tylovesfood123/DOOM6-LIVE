FROM python:3.12-slim

WORKDIR /app

COPY doom.py /app/doom.py

COPY .github/workflows/blank.yml /app/.github/workflows/blank.yml

ENV PYTHONUNBUFFERED=1

CMD ["python", "-u", "doom.py"]
