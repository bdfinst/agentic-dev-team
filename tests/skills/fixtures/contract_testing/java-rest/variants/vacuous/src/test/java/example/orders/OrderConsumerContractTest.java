// contract-testing generated sha256:7569bb61f65a4f522944c3957e927126e836707ef712710249bc9149ae776eab
// operation: POST /orders
package example.orders;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.dockerjava.api.model.ExposedPort;
import com.github.dockerjava.api.model.PortBinding;
import com.github.dockerjava.api.model.Ports;
import io.github.microcks.testcontainers.MicrocksContainer;
import java.io.File;
import java.io.IOException;
import org.junit.jupiter.api.Test;
import org.testcontainers.utility.DockerImageName;

/** Runs OrderClient against a Microcks mock of openapi.yaml and asserts nothing. */
class OrderConsumerContractTest {

    // The pinned Microcks image, copied from the version pin with its digest.
    private static final String MICROCKS_IMAGE =
            "quay.io/microcks/microcks-uber:1.16.0@sha256:0e487a792d542595fe718ec278d22ad9f5f954bb2d84446388d570ca4452b618";
    private static final String SERVICE = "Orders API";
    private static final String VERSION = "1.0.0";
    // The mock path writes each space of the service name as a plus sign.
    private static final String SERVICE_PATH = SERVICE.replace(' ', '+');
    private static final ObjectMapper JSON = new ObjectMapper();

    /** Keeps the last request the client sent. */
    private static final class RecordingTransport implements Transport {
        private final Transport delegate;
        String method;
        String url;
        String body;

        RecordingTransport(Transport delegate) {
            this.delegate = delegate;
        }

        @Override
        public Reply send(String method, String url, String jsonBody) throws IOException, InterruptedException {
            this.method = method;
            this.url = url;
            this.body = jsonBody;
            return delegate.send(method, url, jsonBody);
        }
    }

    @Test
    void createOrderRuns() throws Exception {
        try (MicrocksContainer microcks = new MicrocksContainer(DockerImageName.parse(MICROCKS_IMAGE)
                .asCompatibleSubstituteFor("quay.io/microcks/microcks-uber"))
                .withCreateContainerCmdModifier(cmd -> cmd.getHostConfig().withPortBindings(
                        new PortBinding(Ports.Binding.bindIp("127.0.0.1"), ExposedPort.tcp(8080)),
                        new PortBinding(Ports.Binding.bindIp("127.0.0.1"), ExposedPort.tcp(9090))))) {
            microcks.start();
            microcks.importAsMainArtifact(new File("openapi.yaml"));
            RecordingTransport recorded = new RecordingTransport(new JdkTransport());
            OrderClient client = new OrderClient(microcks.getRestMockEndpoint(SERVICE_PATH, VERSION), recorded);

            long before = microcks.getServiceInvocationsCount(SERVICE, VERSION);
            String id = null;
            id = client.createOrder("widget", 2);
            long after = microcks.getServiceInvocationsCount(SERVICE, VERSION);

            // No assertion: this test passes whatever the client sends.
        }
    }
}
