# Service Famoco : seul service destiné à être déployé chez EPITECH.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 appuser \
    && mkdir /app/data && chown appuser:appuser /app/data
COPY common ./common
COPY famoco_api ./famoco_api
COPY scripts ./scripts
COPY admin ./admin
USER appuser
EXPOSE 8000
CMD ["uvicorn", "famoco_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-server-header", "--proxy-headers"]
