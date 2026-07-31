# Use the official Microsoft Playwright Python base image which includes pre-installed browsers
FROM mcr.microsoft.com/playwright/python:v1.48.0-noble

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    MAX_CONCURRENT_BROWSERS=5

# Set working directory inside the container
WORKDIR /app

# Copy dependency definition file
COPY requirements.txt .

# Install dependencies (caching layer optimized)
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Ensure Playwright browser binaries are present and configured
RUN playwright install chromium

# Copy the rest of the application files
COPY . .

# Create persistent data directories, create non-root user, and set ownership
RUN mkdir -p /app/data /app/logs /app/config/sessions && \
    addgroup --system app && adduser --system --group app && \
    chown -R app:app /app && \
    chown -R app:app /ms-playwright

# Expose API dashboard port
EXPOSE 8000

# Run as non-root user
USER app

# Start the uvicorn FastAPI backend server
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
