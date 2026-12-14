package example.orders;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;

/** Consumer of the Orders API. */
public final class OrderClient {

    private static final ObjectMapper JSON = new ObjectMapper();

    private final String baseUrl;
    private final Transport transport;

    public OrderClient(String baseUrl, Transport transport) {
        this.baseUrl = baseUrl;
        this.transport = transport;
    }

    /** Creates an order and returns its id. A null field is left out of the request. */
    public String createOrder(String sku, Integer quantity) throws IOException, InterruptedException {
        ObjectNode body = JSON.createObjectNode();
        if (sku != null) {
            body.put("sku", sku);
        }
        if (quantity != null) {
            body.put("quantity", quantity);
        }
        Transport.Reply reply = transport.send("POST", baseUrl + "/orders", JSON.writeValueAsString(body));
        if (reply.status() != 201) {
            throw new IOException("order not created: HTTP " + reply.status());
        }
        JsonNode order = JSON.readTree(reply.body());
        return order.get("id").asText();
    }
}
