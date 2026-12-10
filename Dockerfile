FROM python:3.13-slim-trixie

WORKDIR /app

ARG CODEX_VERSION=0.175.0
ARG CLAUDE_VERSION=2.1.340
RUN apt-get update \
    && apt-get install -y --no-install-recommends bubblewrap git nodejs npm ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && npm install --global "@openai/codex@${CODEX_VERSION}" "@anthropic-ai/claude-code@${CLAUDE_VERSION}" \
    && npm cache clean --force

COPY requirements.txt requirements-core.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY tps/ tps/
COPY templates/ templates/
COPY static/ static/
COPY skill-base/ skill-base/

ENV AI_ARCHITECT_HOST=0.0.0.0 \
    AI_ARCHITECT_PORT=8000 \
    AI_ARCHITECT_DATA=/data/db \
    AI_ARCHITECT_OUTPUT=/data/output \
    AI_ARCHITECT_WORKSPACE=/data/workspace \
    CODEX_HOME=/data/codex \
    CLAUDE_CONFIG_DIR=/data/claude

RUN useradd --create-home --shell /bin/bash tps \
    && install -d -o tps -g tps -m 0700 /data /data/db /data/output /data/workspace /data/codex /data/claude
VOLUME ["/data"]

USER tps

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "tps.app:app", "--host", "0.0.0.0", "--port", "8000"]
