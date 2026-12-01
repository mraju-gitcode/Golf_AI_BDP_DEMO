# GolfPM Assist: one container for the agent, the API and the web console (React build in ui/dist).
# The same image runs on AWS (ECS/App Runner), Azure (Container Apps) and Snowflake (Snowpark Container Services).
# Snowflake needs linux/amd64:  docker build --platform linux/amd64 -t golfpm-assist:latest .
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /app

COPY requirements.txt requirements-snowflake.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-snowflake.txt

COPY golfpm ./golfpm
COPY data ./data
COPY ui/dist ./ui/dist
COPY web ./web

# Runtime files (case store, order DB cache) live here; mount a volume to keep them across restarts.
RUN mkdir -p /app/data/runtime
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["sh", "-c", "uvicorn golfpm.api:app --host 0.0.0.0 --port ${PORT}"]
