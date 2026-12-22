# Renamarr for a home server. See README "Run it on a home server".
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
ENV RENAMARR_DATA=/config RENAMARR_HOST=0.0.0.0 RENAMARR_PORT=8787
EXPOSE 8787
CMD ["renamarr", "--no-browser"]
