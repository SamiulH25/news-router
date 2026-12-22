FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY newsrouter ./newsrouter
RUN uv sync --frozen --no-dev
ENV NEWSROUTER_MODEL_DIR=/app/models
RUN newsrouter download-model
RUN useradd --system app
USER app
CMD ["newsrouter", "serve", "--host", "0.0.0.0"]
