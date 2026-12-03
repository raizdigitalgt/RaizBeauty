FROM node:24-bookworm-slim AS build
WORKDIR /srv/raiz
COPY package*.json ./
RUN npm ci
COPY . .
ARG API_BASE_URL=http://backend:8000
ENV NEXT_TELEMETRY_DISABLED=1 API_BASE_URL=$API_BASE_URL
RUN npm run build

FROM node:24-bookworm-slim
WORKDIR /srv/raiz
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 API_BASE_URL=http://backend:8000 HOSTNAME=0.0.0.0
COPY --from=build /srv/raiz/.next/standalone ./
COPY --from=build /srv/raiz/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]

