FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# Named, non-login image identities selected only by Scenario 2 Compose.
RUN groupadd -g 21201 iiot-analytics && useradd --uid 21201 --gid 21201 --no-create-home --no-log-init --shell /usr/sbin/nologin iiot-analytics
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
EXPOSE 8000
CMD ["python", "-u", "service.py"]
