FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY services/worker/worker.py ./worker.py

CMD ["python", "worker.py"]
