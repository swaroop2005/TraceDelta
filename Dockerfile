# Single image for the TraceDelta MCP server, web workspace, and demo services.
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

COPY pyproject.toml README.md ./
COPY tracedelta ./tracedelta
COPY demo ./demo
COPY scripts ./scripts

RUN pip install --upgrade pip && pip install .

# Default: TraceDelta MCP over HTTP. Overridden per-service in compose.
ENV TRANSPORT_MODE=http MCP_SERVER_HOST=0.0.0.0 MCP_SERVER_PORT=9000
EXPOSE 9000 8700 8080 8081
CMD ["tracedelta-mcp"]
