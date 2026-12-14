package example.widgets;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

/** Consumer of the Widgets API. */
public final class WidgetClient {

    private final String baseUrl;
    private final HttpClient http = HttpClient.newHttpClient();

    public WidgetClient(String baseUrl) {
        this.baseUrl = baseUrl;
    }

    public String fetchWidget(String id) throws IOException, InterruptedException {
        HttpRequest request = HttpRequest.newBuilder(URI.create(baseUrl + "/widgets/" + id)).GET().build();
        return http.send(request, HttpResponse.BodyHandlers.ofString()).body();
    }
}
