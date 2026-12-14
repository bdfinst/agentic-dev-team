package example.orders;

import java.io.IOException;

/** Sends one HTTP request. The seam that lets a test record what the client sends. */
public interface Transport {

    record Reply(int status, String body) {}

    Reply send(String method, String url, String jsonBody) throws IOException, InterruptedException;
}
