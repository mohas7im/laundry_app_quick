# React front end: built once, served by nginx, which also proxies /api/ to the api service.
FROM node:22-alpine AS build
WORKDIR /src
COPY client/package.json client/package-lock.json ./
RUN npm ci
COPY client/ .
RUN npm run build

FROM nginx:alpine
COPY deploy/hostinger/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html
