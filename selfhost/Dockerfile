FROM python:3.12-alpine
# Zero-dependency stdlib app: small image, low supply-chain risk.
# tzdata so TZ (default UTC) can be set to your timezone.
RUN apk add --no-cache tzdata \
 && adduser -D -u 10001 bridge && mkdir -p /data && chown bridge:bridge /data
WORKDIR /app
COPY app.py wrapper.py /app/
USER bridge
# Safe defaults: loopback only. Set BIND_HOST to your private-network IP
# (e.g. your VPN/Tailscale address) in compose.yaml / .env to reach it
# from your assistants. Never bind 0.0.0.0 on a public interface:
# access control is source-IP allowlist only.
ENV DATA_DIR=/data BIND_HOST=127.0.0.1 BRIDGE_PORT=8790 \
    TZ=UTC PYTHONUNBUFFERED=1
EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -q -O /dev/null "http://${BIND_HOST}:${BRIDGE_PORT:-8790}/healthz" || exit 1
CMD ["python3", "/app/wrapper.py"]
