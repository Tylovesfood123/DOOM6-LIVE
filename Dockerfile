
FROM python:3.12-slim

WORKDIR /app

COPY doom_v13.py .
COPY doom_v14.py .
COPY doom_flow.py .
COPY doom_v141.py .

RUN mkdir -p /data

ENV PYTHONUNBUFFERED=1
ENV DOOM_DB=/data/doom_v14.sqlite

CMD ["sh", "-c", "mkdir -p /data && python -u doom_v141.py"]
