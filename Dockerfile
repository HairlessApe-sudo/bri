FROM python:3.14.10-slim-bookworm@sha256:e60ad028afdcdd14772a3d46decf0eaf616720f9102aeb4397a2045ff6718c3d
ENV PGSSLROOTCERT=/app/deploy/supabase-root-2021.crt
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1     BRI_ENVIRONMENT=hosted-development BRI_AUTH_MODE=disabled BRI_DEV_AUTH_ENABLED=false
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt     && groupadd --gid 10001 bri && useradd --uid 10001 --gid 10001 --no-create-home bri
COPY src/bri/ ./src/bri/
COPY api/index.py ./api/index.py
COPY deploy/backend.py ./deploy/backend.py
COPY scripts/demo05/worker.py ./scripts/demo05/worker.py
COPY deploy/supabase-root-2021.crt ./deploy/supabase-root-2021.crt
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "deploy.backend"]
