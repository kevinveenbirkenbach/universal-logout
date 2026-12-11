FROM mcr.microsoft.com/playwright:v1.66.0-jammy@sha256:41b22a30d6840075a1293dca2774c05b79d3fa3449459b3797c655e1c72f8904

WORKDIR /work
COPY package.json package-lock.json ./
RUN npm ci && npx playwright install --with-deps

COPY playwright.config.js ./
COPY tests ./tests
CMD ["npm", "test"]
