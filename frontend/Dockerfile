# syntax=docker/dockerfile:1
# "dev": Vite-Dev-Server mit Hot-Reload · "prod": statische Dateien hinter Nginx (ohne Root-Rechte)

FROM node:22-alpine AS deps
WORKDIR /app
RUN chown node:node /app
USER node
COPY --chown=node:node package.json package-lock.json* ./
# Mit eingechecktem Lockfile reproduzierbar (npm ci), sonst npm install
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

FROM deps AS dev
COPY --chown=node:node . .
EXPOSE 5173
CMD ["npm", "run", "dev"]

FROM deps AS build
COPY --chown=node:node . .
RUN npm run build

FROM nginx:1.30-alpine AS prod
# Offizielles Nginx-Image (bekommt Sicherheitsupdates schneller als nginx-unprivileged), hier
# selbst auf Betrieb ohne Root umgestellt: PID-Datei nach /tmp (im Produktivbetrieb ein
# tmpfs), Zwischenspeicher ebenfalls (siehe nginx.conf), Lauf als Benutzer nginx (UID 101).
# apk upgrade spielt Sicherheitsupdates des Basis-Images ein (der Image-Scan der Pipeline prüft das).
RUN apk upgrade --no-cache \
 && sed -i -e '/^user /d' -e 's,^pid .*,pid /tmp/nginx.pid;,' /etc/nginx/nginx.conf \
 && chown -R 101:0 /var/cache/nginx /etc/nginx/conf.d \
 && chmod -R g+w /var/cache/nginx /etc/nginx/conf.d
USER 101
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
