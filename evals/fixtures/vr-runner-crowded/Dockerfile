FROM node:22-alpine
WORKDIR /app
COPY package.json ./
COPY src ./src
COPY config.json /etc/contract-runner/config.json
ENV CONFIG_PATH=/etc/contract-runner/config.json
USER node
ENTRYPOINT ["node", "src/cli.js"]
