FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN VITE_PUBLIC_READ_ONLY=1 npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    AEROTRACE_PROCESSED_DIR=/corpus/processed \
    AEROTRACE_INDEX_DIR=/corpus/indexes \
    AEROTRACE_VECTOR_PATH=/vectors/fasttext-aerotrace.npz \
    AEROTRACE_DELTA_DIR=/state/delta
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /state/delta /corpus /vectors \
    && chown -R appuser:appuser /state
COPY backend/app/ /app/backend/app/
COPY --from=frontend /build/dist/ /app/frontend/dist/
WORKDIR /app/backend
USER 10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.public_web:app", "--host", "0.0.0.0", "--port", "8000"]
