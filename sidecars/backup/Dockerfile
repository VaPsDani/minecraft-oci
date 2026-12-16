FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tar gzip jq && \
    pip install --no-cache-dir oci-cli mcrcon && \
    apt-get clean && rm -rf /var/lib/apt/lists/*
COPY backup.sh /backup.sh
COPY loop.sh /loop.sh
COPY rcon.py /rcon.py
RUN chmod +x /backup.sh /loop.sh
CMD ["/loop.sh"]
