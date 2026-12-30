FROM python:3.12-slim-bookworm
WORKDIR /opt/zc
COPY lab/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && useradd -m -u 10001 labuser
COPY lab /opt/zc/lab
COPY web/lab.html /opt/zc/web/lab.html
COPY web/assets/lab.css web/assets/lab.js /opt/zc/web/assets/
COPY tests/test_lab_integration.py /opt/zc/tests/test_lab_integration.py
RUN mkdir /outbox && chown labuser:labuser /outbox
USER labuser
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "lab.http_server"]
