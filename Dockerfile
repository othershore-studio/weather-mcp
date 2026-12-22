# weather-mcp — thin MCP proxy over Open-Meteo (free, keyless).
#   serve: weather-mcp serve --transport http --host 0.0.0.0   (WEATHER_MCP_TOKEN set; WEATHER_PUBLIC_URL
#   = a browser-reachable base URL so the card link resolves client-side in OWUI)
# Stateless; holds no key (Open-Meteo needs none). Returns weather DATA + a card image by capability link.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# DejaVu Sans: a card font with full Latin coverage (Pillow's built-in font has no accented letters).
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv
COPY pyproject.toml uv.lock LICENSE README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/healthz').status!=200)"
ENTRYPOINT ["weather-mcp"]
CMD ["serve", "--transport", "http", "--host", "0.0.0.0", "--port", "8000"]
