FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=1 \
    TOKENIZERS_PARALLELISM=false

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system veridict \
    && useradd --system --gid veridict --create-home veridict
WORKDIR /app

COPY pyproject.toml uv.lock ./
# Install dependencies via uv, then strip unused pip/ensurepip (eliminates bundled vendor CVEs).
RUN pip install --no-cache-dir uv \
    && uv sync --frozen --no-dev \
    && rm -rf /usr/local/lib/python3.13/site-packages/pip* \
              /usr/local/lib/python3.13/ensurepip* \
              /usr/local/bin/pip*

COPY packages ./packages
COPY services ./services
COPY migrations ./migrations

USER veridict
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["uv", "run", "--no-sync", "uvicorn", "services.api.main:app", "--host", "127.0.0.1", "--port", "8000"]
