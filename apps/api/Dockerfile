FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --create-home --uid 10001 app
COPY pyproject.toml ./
COPY synqra_api ./synqra_api
COPY config ./config
COPY alembic ./alembic
COPY alembic.ini ./
RUN pip install --no-cache-dir .
USER app
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "synqra_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
