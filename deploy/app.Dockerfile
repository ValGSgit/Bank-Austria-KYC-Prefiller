# The application without anything that opens documents. Build from the repository's root:
#   docker build -f deploy/app.Dockerfile -t kyc-app .
ARG BASE=python:3.13-slim
FROM ${BASE}
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY backend/app app
COPY backend/scripts scripts
COPY backend/samples samples
RUN install -d -o 10002 -g 10050 -m 2770 /run/reader && install -d -o 10002 -g 10050 -m 0750 /data /anchors
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10002:10050
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
