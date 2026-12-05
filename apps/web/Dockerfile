ARG NODE_IMAGE=node:24.22.3-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530
FROM ${NODE_IMAGE} AS build
ENV NEXT_TELEMETRY_DISABLED=1 EVINEXUS_STANDALONE=1
RUN --mount=type=bind,source=.,target=/source,readonly \
    --mount=type=secret,id=build_ca,required=false \
    --mount=type=tmpfs,target=/repo \
    mkdir -p /repo/apps/web /repo/docs \
    && cp /source/docs/design-tokens.css /repo/docs/ \
    && cp -R /source/apps/web/. /repo/apps/web/ \
    && cd /repo/apps/web \
    && if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi \
    && npm ci --cache /repo/npm-cache \
    && npm run build \
    && cp -R .next/standalone /output \
    && cp -R .next/static /output/apps/web/.next/static

FROM ${NODE_IMAGE}
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build --chown=node:node /output/ /app/
USER node
CMD ["node", "/app/apps/web/server.js"]
