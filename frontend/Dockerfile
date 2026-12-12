# Frontend image: build the SPA, then serve it from nginx with the API proxied on the same origin.
# Build context is the repository root (the nginx config lives in deploy/).
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
COPY brand/ /app/brand/
RUN npm run build

FROM nginx:1.27-alpine AS runtime
COPY --from=build /app/dist /usr/share/nginx/html
COPY deploy/nginx/rasd.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
