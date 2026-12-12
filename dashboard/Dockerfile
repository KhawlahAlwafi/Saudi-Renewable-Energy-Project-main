# Build from the project root:  docker build -f dashboard/Dockerfile -t renewable-dashboard .
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY dashboard/requirements.txt dashboard-requirements.txt
RUN pip install --no-cache-dir -r dashboard-requirements.txt
COPY database/ ./database/
COPY dashboard/ ./dashboard/
EXPOSE 8501
CMD ["streamlit", "run", "dashboard/app.py", "--server.address=0.0.0.0", "--server.port=8501"]
