import { WebSocketServer } from "ws";

import { handleSay } from "./handlers/say";

const wss = new WebSocketServer({ port: 8081 });

wss.on("connection", (socket) => {
  socket.on("message", (data) => handleSay(socket, data.toString()));
});
