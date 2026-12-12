# Backend image: the API and the worker share this image; the command selects the role.
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# Dependencies are installed from the manifest alone, so this layer is only rebuilt when
# pyproject.toml changes, not on every source edit.
FROM base AS deps
COPY pyproject.toml ./
RUN python - <<'PY' > /tmp/requirements.txt
import tomllib
with open("pyproject.toml", "rb") as f:
    print("\n".join(tomllib.load(f)["project"]["dependencies"]))
PY
RUN pip install --no-cache-dir -r /tmp/requirements.txt

FROM base AS runtime
COPY --from=deps /usr/local/lib/python3.13/site-packages /usr/local/lib/python3.13/site-packages
COPY --from=deps /usr/local/bin /usr/local/bin
COPY . /app
ENV PYTHONPATH=/app
# Run as a non-root user; the storage directory is the only writable path the application needs.
RUN useradd --system --uid 10001 --create-home rasd \
 && mkdir -p /var/lib/rasd/storage && chown -R rasd:rasd /var/lib/rasd
USER rasd
ENV RASD_STORAGE_DIR=/var/lib/rasd/storage
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=4).status==200 else 1)"
CMD ["uvicorn", "rasd.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
