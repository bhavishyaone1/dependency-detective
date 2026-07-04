FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy requirement files and install Python dependencies
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy all application files
COPY config.py tools.py llm.py agent.py telemetry.py diff_parser.py comment_formatter.py entrypoint.py ./

# Define entrypoint command
ENTRYPOINT ["python", "-u", "/app/entrypoint.py"]
