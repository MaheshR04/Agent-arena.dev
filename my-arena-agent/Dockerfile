# Use a lightweight python base image
FROM python:3.11-slim

WORKDIR /app

# Install dependencies first for build caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code files
COPY . .

# Run with unbuffered outputs to show logs immediately
CMD ["python", "-u", "agent.py"]
