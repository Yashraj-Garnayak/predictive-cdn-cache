FROM python:3.11-slim AS builder
WORKDIR /app 
COPY pyproject.toml /app/
COPY src/ /app/src/
RUN pip --no-cache-dir install --prefix=/install .
#stage 2
FROM python:3.11-slim AS runner
WORKDIR /app
COPY --from=builder /install /usr/local
COPY api/ /app/api/
COPY web/ /app/web/
RUN useradd --create-home app && mkdir /app/logs && chown app /app/logs
USER app
EXPOSE 8000
CMD ["uvicorn","api.main:app","--host","0.0.0.0","--port","8000"]