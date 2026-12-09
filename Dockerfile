FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt requirements-core.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY tps/ tps/
COPY templates/ templates/
COPY static/ static/
COPY scripts/ scripts/

RUN useradd -r -s /bin/false tps

ENV AI_ARCHITECT_HOST=0.0.0.0 \
    AI_ARCHITECT_PORT=8000 \
    AI_ARCHITECT_WORKSPACE=/data

VOLUME ["/data"]

RUN chown tps /app && chmod +x scripts/start.sh
USER tps

EXPOSE 8000

CMD ["bash", "scripts/start.sh"]
