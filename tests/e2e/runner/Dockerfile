FROM mcr.microsoft.com/playwright:v1.65.2-jammy@sha256:8f1abdf2c107803994031a9e15192ff02442ac4a37897712e8e88b7e35a4d6c3

WORKDIR /work
COPY package.json package-lock.json ./
RUN npm ci && npx playwright install --with-deps

COPY playwright.config.js ./
COPY tests ./tests
CMD ["npm", "test"]
