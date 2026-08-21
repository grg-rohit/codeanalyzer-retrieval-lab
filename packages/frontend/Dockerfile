# ─────────────────────────────────────────────────────────────────────────────
# Stage: base — shared Node layer
# ─────────────────────────────────────────────────────────────────────────────
FROM node:20-alpine AS base

ENV NODE_ENV=development
WORKDIR /app

# ─────────────────────────────────────────────────────────────────────────────
# Stage: deps — install node_modules (cached unless package.json changes)
# ─────────────────────────────────────────────────────────────────────────────
FROM base AS deps

COPY package.json ./
RUN npm install --legacy-peer-deps

# ─────────────────────────────────────────────────────────────────────────────
# Stage: development — live-reload dev server
# ─────────────────────────────────────────────────────────────────────────────
FROM deps AS development

COPY . .
EXPOSE 3000
CMD ["npm", "run", "dev"]

# ─────────────────────────────────────────────────────────────────────────────
# Stage: builder — production build
# ─────────────────────────────────────────────────────────────────────────────
FROM deps AS builder

ENV NODE_ENV=production
COPY . .
RUN npm run build

# ─────────────────────────────────────────────────────────────────────────────
# Stage: production — minimal runtime image, non-root user
# ─────────────────────────────────────────────────────────────────────────────
FROM node:20-alpine AS production

ENV NODE_ENV=production
WORKDIR /app

RUN addgroup --gid 1001 appgroup \
    && adduser --uid 1001 --ingroup appgroup --disabled-password appuser

COPY --from=builder --chown=appuser:appgroup /app/.next/standalone ./
COPY --from=builder --chown=appuser:appgroup /app/.next/static ./.next/static
COPY --from=builder --chown=appuser:appgroup /app/public ./public

USER appuser
EXPOSE 3000
CMD ["node", "server.js"]
