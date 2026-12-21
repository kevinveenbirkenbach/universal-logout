FROM mcr.microsoft.com/playwright:v1.66.1-jammy@sha256:5998689d6e9096a1dcf8340e960a35fe4369b933bc0746d0e1ec83348e084673

WORKDIR /work
COPY package.json package-lock.json ./
RUN npm ci && npx playwright install --with-deps

COPY playwright.config.js ./
COPY tests ./tests
CMD ["npm", "test"]
