FROM python:3.12.11-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV WARRANT_HOST=0.0.0.0 WARRANT_PORT=8000 WARRANT_DB=/app/out/ledger.db
COPY run.py pyproject.toml requirements.txt ./
COPY src ./src
COPY data ./data

# docker build --target test -t warrant-test . && docker run --rm warrant-test
FROM base AS test
COPY requirements-test.txt ./
RUN pip install --no-cache-dir -r requirements-test.txt
COPY tests ./tests
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

# Default image: no third-party packages at all
FROM base AS app
RUN useradd --create-home --shell /bin/false warrant \
    && mkdir -p /app/out \
    && chown -R warrant:warrant /app/out
USER warrant
EXPOSE 8000
VOLUME ["/app/out"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('WARRANT_PORT','8000')+'/health',timeout=3).read()"]
CMD ["python", "run.py", "serve"]
#CMD ["python", "run.py", "run"]
