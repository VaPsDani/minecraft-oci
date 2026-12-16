FROM python:3.12-slim
RUN pip install --no-cache-dir oci mcrcon
COPY watcher.py /watcher.py
CMD ["python", "-u", "/watcher.py"]
