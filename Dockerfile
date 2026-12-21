FROM python:3.12-slim

WORKDIR /app
COPY app ./app
COPY data ./data

ENV WORKFLOW_DB=/data/workflow.db
RUN mkdir -p /data && useradd --create-home demo && chown -R demo /data /app
USER demo

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["python", "-m", "app", "serve", "--host", "0.0.0.0", "--port", "8000"]
