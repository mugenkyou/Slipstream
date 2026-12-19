# Slipstream backend — runs on AWS (EC2 / App Runner / ECS). Browser runs headless here; use
# BROWSER_MODE=agentcore for the AWS-managed cloud browser with live view.
FROM python:3.11-slim-bookworm
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 slipstream \
    && mkdir /data \
    && chown slipstream:slipstream /data
COPY app ./app
COPY eval/results ./eval/results
ENV PORT=8080 BROWSER_HEADLESS=1 DATA_DIR=/data
USER slipstream
VOLUME ["/data"]
EXPOSE 8080
CMD ["python", "-m", "app.main"]
