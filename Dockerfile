FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV ROPEYARD_DB=/data/ropeyard.db
RUN mkdir -p /data
EXPOSE 12840
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "12840"]
