
FROM python:3.12-slim

WORKDIR /app

COPY doom_v13.py /app/doom_v13.py

ENV PYTHONUNBUFFERED=1

CMD ["python", "-u", "doom_v13.py"]
