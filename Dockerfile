FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src \
    TRIAGE_DATA_DIR=/app/data TRIAGE_REPORTS_DIR=/app/reports

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY data ./data

# Run as a non-root user; reports are the only writable path.
RUN useradd --create-home --uid 10001 app && mkdir -p /app/reports && chown app /app/reports
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8000), 2)"
CMD ["python", "-m", "triage_mcp.server", "--http", "--host", "0.0.0.0", "--port", "8000"]
