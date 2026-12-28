# Dockerfile for cymais-logout-service
FROM node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498 AS assets
WORKDIR /assets
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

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
COPY app.py gate.py gunicorn.conf.py healthcheck.py listener.py translations.yml ./
COPY templates/ ./templates/
COPY --from=assets /assets/node_modules/bootstrap/dist/ ./node_modules/bootstrap/dist/
COPY --from=assets /assets/node_modules/bootstrap/LICENSE ./node_modules/bootstrap/
COPY --from=assets /assets/node_modules/@popperjs/core/LICENSE.md ./node_modules/@popperjs/core/

USER 10001:10001

# Expose the logout service port dynamically
EXPOSE ${LOGOUT_PORT}

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "healthcheck.py"]

# Start the Flask app with Gunicorn, binding to dynamic port
CMD ["gunicorn", "--worker-class", "gthread", "--threads", "8", "app:app"]
