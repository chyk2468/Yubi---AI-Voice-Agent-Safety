# Pinned base image. The runtime needs no third-party Python packages.
FROM python:3.11.9-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY src ./src
COPY samples ./samples

# One command: generate synthetic calls, audit them as one stream, write out/report.json.
CMD ["python", "-m", "src.main"]
