# Day-ahead VIC demand forecasting pipeline.
#   docker build -t nem-forecast .
#   docker run --rm -e DATABASE_URL=... nem-forecast run --train
FROM python:3.13-slim

# LightGBM needs the OpenMP runtime, which the slim image doesn't include
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# 1) Dependencies only: this layer is cached and rebuilt ONLY when pyproject.toml changes
COPY pyproject.toml ./
RUN mkdir -p src && touch src/__init__.py \
    && pip install . \
    && pip uninstall -y nem-demand-forecast \
    && rm -rf src build *.egg-info

# 2) The project itself: code changes rebuild only from here (seconds, not minutes)
COPY src ./src
COPY sql ./sql
COPY data/reference ./data/reference
RUN pip install --no-deps -e .

# Don't run as root
RUN useradd --create-home app && chown -R app /app
USER app

ENTRYPOINT ["forecast"]
CMD ["--help"]