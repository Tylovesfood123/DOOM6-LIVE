
FROM python:3.12-slim

WORKDIR /app

COPY doom_v13.py .
COPY doom_v14.py .
COPY doom_flow.py .
COPY doom_v141.py .

ENV PYTHONUNBUFFERED=1

CMD ["python", "-u", "doom_v141.py"]
