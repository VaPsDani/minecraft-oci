FROM python:3.12-slim
RUN pip install --no-cache-dir oci mcrcon
COPY producer.py /producer.py
CMD ["python", "-u", "/producer.py"]
