FROM python:3.11-slim AS base

# libpq for psycopg2-binary's runtime; build deps + pango/cairo for weasyprint
# (PDF generation, WP08). psycopg2-binary bundles its own libpq internally,
# but libpq5 is kept explicit here in case a future dependency links against
# the system one.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 gcc g++ \
        libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf2.0-0 \
        fonts-dejavu-core fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN useradd --system --uid 10001 --create-home fashion
USER fashion

EXPOSE 8000

CMD ["gunicorn", "app.main:app", "-k", "uvicorn.workers.UvicornWorker", \
     "--bind", "0.0.0.0:8000", "--workers", "3"]
