FROM ghcr.io/astral-sh/uv:0.13.16@sha256:492bbd8e3e2c99944a4c1d7b27710e89394d969552b744997797029223094c09 AS uv
FROM python:3.13.15-slim-bookworm@sha256:2325bb286ec344af3e5898cc224b5844e2707ac6e26b1632516fd3edc84a5e26

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HF_HOME=/data HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    uv sync --locked --no-dev --no-cache --no-managed-python && uv pip check
RUN useradd --uid 10001 --create-home --home-dir /data --shell /usr/sbin/nologin speech
COPY pocket_tts_wyoming/ pocket_tts_wyoming/
COPY UPSTREAM.md ./
USER speech
EXPOSE 10200
HEALTHCHECK --interval=30s --timeout=8s --start-period=5m --retries=3 \
    CMD ["python", "-m", "pocket_tts_wyoming", "--health"]
ENTRYPOINT ["python", "-m", "pocket_tts_wyoming"]
CMD ["--host", "0.0.0.0"]
