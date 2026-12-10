package example.orders;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicInteger;

/** Provider of the Orders API, with an in-memory order counter. */
public final class OrderServer {

    private static final ObjectMapper JSON = new ObjectMapper();

    private final HttpServer server;
    private final AtomicInteger nextId = new AtomicInteger(1);

    public OrderServer(String host, int port) throws IOException {
        server = HttpServer.create(new InetSocketAddress(host, port), 0);
        server.createContext("/orders", this::handle);
    }

    public void start() {
        server.start();
    }

    public void stop() {
        server.stop(0);
    }

    public int port() {
        return server.getAddress().getPort();
    }

    private void handle(HttpExchange exchange) throws IOException {
        if (!"POST".equals(exchange.getRequestMethod())) {
            reply(exchange, 405, "{}");
            return;
        }
        JsonNode body = JSON.readTree(exchange.getRequestBody());
        if (!body.path("sku").isTextual() || !body.path("quantity").canConvertToInt()
                || body.get("quantity").asInt() < 1) {
            reply(exchange, 400, "{}");
            return;
        }
        ObjectNode order = JSON.createObjectNode();
        order.put("id", "o-" + nextId.getAndIncrement());
        order.put("sku", body.get("sku").asText());
        order.put("quantity", body.get("quantity").asInt());
        reply(exchange, 201, JSON.writeValueAsString(order));
    }

    private static void reply(HttpExchange exchange, int status, String json) throws IOException {
        byte[] bytes = json.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
        exchange.close();
    }
}
