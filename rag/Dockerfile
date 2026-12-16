FROM python:3.12-slim
RUN pip install --no-cache-dir oci oracledb mcrcon anthropic
COPY bot.py /bot.py
CMD ["python", "-u", "/bot.py"]
