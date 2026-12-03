FROM node:22-alpine
WORKDIR /app
COPY package.json index.js ./
ENV PORT=8080
EXPOSE 8080
USER node
CMD ["node", "index.js"]
