# Container khao sat sun_khaosat (B47): mot container = API Khaosat/api.py + ban build giao dien Frontend/src/khaosat.
# Build tu GOC repo (context "."; .dockerignore goc chi cho vao Khaosat/ va phan Frontend can cho build:khaosat):
#   docker compose -p sun build khaosat
# Khong dung chung image / dist voi sun_frontend.

# ========== Stage 1: build giao dien (node:18 — cung image nen stage build cua sun_frontend) ==========
FROM node:18 AS giaodien
WORKDIR /app/Frontend
COPY Frontend/package.json Frontend/package-lock.json ./
RUN npm ci
COPY Frontend/vite.khaosat.config.js ./
COPY Frontend/src/khaosat ./src/khaosat
RUN npm run build:khaosat

# ========== Stage 2: API ==========
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY Khaosat/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY Khaosat/ ./Khaosat/
COPY --from=giaodien /app/Frontend/dist-khaosat ./Frontend/dist-khaosat
# Khong chay bang root: lo loi trong API cung khong ghi duoc vao image
RUN useradd --system --no-create-home --uid 10082 khaosat
USER khaosat
EXPOSE 18082
CMD ["uvicorn", "Khaosat.api:app", "--host", "0.0.0.0", "--port", "18082"]
