# Etapa 1: construcción de la SPA
FROM node:24-alpine AS construccion
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# Etapa 2: nginx
FROM nginx:1.30-alpine
RUN apk add --no-cache openssl \
    && mkdir -p /var/cache/nginx/client_temp /var/cache/nginx/proxy_temp /var/cache/nginx/fastcgi_temp \
        /var/cache/nginx/uwsgi_temp /var/cache/nginx/scgi_temp /var/lib/nginx/ssl \
    && chown -R nginx:nginx /var/cache/nginx /var/lib/nginx

COPY nginx-main.conf /etc/nginx/nginx.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=construccion /app/dist /usr/share/nginx/html
COPY entrypoint.sh /entrypoint.sh
RUN chmod 0555 /entrypoint.sh

USER nginx
EXPOSE 8080 8443
ENTRYPOINT ["/entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
