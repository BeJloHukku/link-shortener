FROM python:3.14.8-slim AS build

WORKDIR /app
RUN pip install --no-cache-dir uv==0.13.1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.14.8-slim

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH="/app/src" PYTHONDONTWRITEBYTECODE=1
COPY --from=build /app/.venv /app/.venv
COPY src ./src
COPY alembic.ini .
COPY migrations ./migrations
USER 10001:10001
EXPOSE 8000

CMD ["uvicorn", "shortener.main:app", "--host", "0.0.0.0", "--port", "8000"]
