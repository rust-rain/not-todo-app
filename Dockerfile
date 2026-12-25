FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md AGENTS.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev
ENV NOTTODO_DB=/data/nottodo.db
VOLUME /data
EXPOSE 8765
CMD ["uv", "run", "--no-sync", "nottodo", "serve", "--host", "0.0.0.0", "--port", "8765"]
