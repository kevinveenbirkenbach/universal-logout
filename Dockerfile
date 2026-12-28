# Dockerfile for cymais-logout-service
FROM python:3.11-slim@sha256:db20d8506e2f15b6db39b40b6015ca46bae855dec6dd326d462cfe79ae972893

# Build argument for container port (default 8000)
ARG LOGOUT_PORT=8000
# Expose port environment variable
ENV LOGOUT_PORT=${LOGOUT_PORT}
ENV LOGOUT_BIND_HOST=0.0.0.0

# Set working directory
WORKDIR /app

# Install dependencies
COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.txt \
 && pip uninstall --yes pip setuptools wheel \
 && groupadd --system --gid 10001 logout \
 && useradd --system --uid 10001 --gid logout --no-create-home --shell /usr/sbin/nologin logout

# Copy application code
COPY app.py gate.py translations.yml ./
COPY templates/ ./templates/

USER 10001:10001

# Expose the logout service port dynamically
EXPOSE ${LOGOUT_PORT}

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request as u; u.build_opener(u.ProxyHandler({})).open('http://' + os.environ['LOGOUT_BIND_HOST'] + ':' + os.environ['LOGOUT_PORT'] + '/', timeout=4)"]

# Start the Flask app with Gunicorn, binding to dynamic port
CMD ["/bin/sh", "-c", "exec gunicorn --bind ${LOGOUT_BIND_HOST}:${LOGOUT_PORT} --worker-class gthread --threads 8 app:app"]
