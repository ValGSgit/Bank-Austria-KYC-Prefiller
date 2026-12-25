# The document reader on its own: no key, no database, no application settings, no web server.
# Build from the repository's root, after backend/scripts/get_ocr_model.py has fetched the models:
#   docker build -f deploy/reader.Dockerfile -t kyc-reader .
# For production, replace the base image with the bank's own or pin it by digest.
ARG BASE=python:3.13-slim
FROM ${BASE}
RUN apt-get update -q && apt-get install -y -q --no-install-recommends tesseract-ocr tesseract-ocr-deu && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY backend/requirements-reader.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements-reader.txt
COPY backend/app/__init__.py app/
COPY backend/app/reader app/reader
COPY backend/models models
# Group 10050 is shared with the application, for the socket only.
RUN install -d -o 10001 -g 10050 -m 2770 /run/reader
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10050
CMD ["python", "-m", "app.reader.service", "/run/reader/socket"]
