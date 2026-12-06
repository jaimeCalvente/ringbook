FROM python:3.14.10-slim
# Optional extras, for local transcription: docker build --build-arg UV_EXTRAS="--extra local-speech" .
ARG UV_EXTRAS=""
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RINGBOOK_DATA_DIR=/data \
    FORWARDED_ALLOW_IPS=127.0.0.1 HF_HOME=/data/models \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project ${UV_EXTRAS} \
 && useradd --uid 10001 --create-home ringbook && mkdir /data && chown ringbook:ringbook /data
COPY ringbook ./ringbook
COPY profiles ./profiles
COPY locales ./locales
COPY fixtures ./fixtures
USER ringbook
EXPOSE 8160
# Behind a TLS proxy: uvicorn trusts X-Forwarded-For/-Proto only from FORWARDED_ALLOW_IPS (comma-separated
# addresses or networks). Set it to the proxy's address; "*" is only safe when nothing else can reach port 8160.
# The app only answers hosts listed in RINGBOOK_ALLOWED_HOSTS (default 127.0.0.1,localhost), so probe 127.0.0.1.
HEALTHCHECK --interval=30s --timeout=3s --start-period=120s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8160/health', timeout=2)"
CMD ["uvicorn", "ringbook.app:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8160", "--proxy-headers", "--no-access-log"]
