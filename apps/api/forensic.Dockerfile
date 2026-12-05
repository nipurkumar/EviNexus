FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN --mount=type=bind,source=.,target=/source,readonly \
    --mount=type=secret,id=build_ca,required=false \
    --mount=type=tmpfs,target=/tmp \
    apt-get update && apt-get install -y --no-install-recommends libseccomp2 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca SSL_CERT_FILE=/run/secrets/build_ca; fi \
    && pip install --no-cache-dir uv==0.13.9 \
    && UV_PROJECT_ENVIRONMENT=/app/.venv UV_LINK_MODE=copy uv sync --project /source --locked --no-dev --no-editable --no-cache \
    && pip uninstall -y uv \
    && cp /source/alembic.ini /app/ \
    && cp -R /source/migrations /app/ \
    && chmod -R a+rX /app/alembic.ini /app/migrations \
    && mkdir -p /app/staging \
    && touch /app/staging/.keep \
    && chown -R 10001:10001 /app/staging \
    && chmod 700 /app/staging
ENV PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:${PATH}"
USER 10001:10001
ENTRYPOINT ["/app/.venv/bin/python", "-m", "evinexus.forensic_worker"]
