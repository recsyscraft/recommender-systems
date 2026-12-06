FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY reader/package*.json ./
RUN npm ci
COPY reader/ ./
RUN npm run build
FROM nginx:stable-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY recommender-systems/deploy/nginx.conf /etc/nginx/templates/default.conf.template
ENV ENGINE_HTTP=http://engine:8080
