# The Python app, serving the API.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked
COPY meridian/ meridian/
COPY tests/ tests/
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "meridian.api:app", "--host", "0.0.0.0", "--port", "8000"]
