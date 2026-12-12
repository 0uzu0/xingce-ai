FROM node:20-alpine AS build

WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

# Unprivileged nginx: the master process never needs root, listens on 8080 and
# keeps its pid/temp files under /tmp. That makes the container work no matter
# which uid the host forces on it (UGOS/Docker UIs sometimes pin a uid, and the
# stock nginx image then dies with
#   mkdir() "/var/cache/nginx/client_temp" failed (13: Permission denied)).
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1
