
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY collector.py .
COPY websocket_producer.py .
COPY websocket_server.py .
COPY websocket_consumer.py .
COPY ingestion.py .
COPY scheduler.py .
COPY process_raw_data.py .
COPY quality_rules.py .
COPY data_sources/kapsarc_renewables.json ./static_data/kapsarc_renewables.json
COPY database/ ./database/

RUN mkdir -p /app/data_sources

CMD ["python", "collector.py"]
