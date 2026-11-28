FROM node:20-alpine

WORKDIR /app

# git & ca-certificates needed by some Baileys transitive deps
RUN apk add --no-cache git ca-certificates

COPY package*.json ./
RUN npm install --omit=dev

COPY src ./src

RUN mkdir -p /app/auth_info /app/logs

EXPOSE 3000

CMD ["node", "src/index.js"]
