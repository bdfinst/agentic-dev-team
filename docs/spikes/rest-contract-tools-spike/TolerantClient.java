// Minimal Java consumer for the tolerance row.
// Usage: java -cp "LIB/*" TolerantClient.java URL [--strict]
// The client was written against openapi.yaml, so Order knows id, sku and quantity.
// The default reader ignores other fields. --strict makes Jackson reject them.
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.Arrays;

public class TolerantClient {
    record Order(String id, String sku, int quantity) {}

    public static void main(String[] args) throws Exception {
        boolean strict = Arrays.asList(args).contains("--strict");
        var mapper = new ObjectMapper()
            .configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, strict);
        var request = HttpRequest.newBuilder(URI.create(args[0])).build();
        var response = HttpClient.newHttpClient().send(request, HttpResponse.BodyHandlers.ofString());
        try {
            Order order = mapper.readValue(response.body(), Order.class);
            System.out.println("ok: order " + order.id() + " x" + order.quantity() + " (" + order.sku() + ")");
        } catch (com.fasterxml.jackson.databind.exc.UnrecognizedPropertyException e) {
            System.err.println("strict client rejects unknown field(s): " + e.getPropertyName());
            System.exit(1);
        }
    }
}
