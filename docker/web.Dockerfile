FROM node:22-slim AS build
WORKDIR /w
COPY app/web/package.json app/web/package-lock.json ./
RUN npm ci
COPY app/web .
RUN npm run build:h5

FROM nginx:alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /w/dist/build/h5 /usr/share/nginx/html
