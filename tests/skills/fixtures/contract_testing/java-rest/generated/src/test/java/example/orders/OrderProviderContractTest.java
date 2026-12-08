// contract-testing generated sha256:8941ffb4e11b812d7e49ab1bf3933f3f5105a04f504fd815920d57ed85f7dcbd
// operation: POST /orders
package example.orders;

import static org.junit.jupiter.api.Assertions.assertTrue;

import com.github.dockerjava.api.model.ExposedPort;
import com.github.dockerjava.api.model.PortBinding;
import com.github.dockerjava.api.model.Ports;
import io.github.microcks.testcontainers.MicrocksContainer;
import io.github.microcks.testcontainers.model.TestCaseResult;
import io.github.microcks.testcontainers.model.TestRequest;
import io.github.microcks.testcontainers.model.TestResult;
import io.github.microcks.testcontainers.model.TestRunnerType;
import java.io.File;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import org.testcontainers.Testcontainers;
import org.testcontainers.utility.DockerImageName;

/** Runs the OPEN_API_SCHEMA runner of Microcks against a locally started OrderServer. */
class OrderProviderContractTest {

    // The pinned Microcks image, copied from the version pin with its digest.
    private static final String MICROCKS_IMAGE =
            "quay.io/microcks/microcks-uber:1.16.0@sha256:0e487a792d542595fe718ec278d22ad9f5f954bb2d84446388d570ca4452b618";
    private static final String SERVICE = "Orders API";
    private static final String VERSION = "1.0.0";
    private static final String OPERATION = "POST /orders";

    @Test
    void orderServerConformsToTheContract() throws Exception {
        OrderServer sut = new OrderServer("127.0.0.1", 0);
        sut.start();
        try {
            // Expose the SUT port before any container starts. A container then reaches the
            // host through host.testcontainers.internal, on every Docker runtime and in Linux CI.
            Testcontainers.exposeHostPorts(sut.port());
            try (MicrocksContainer microcks = new MicrocksContainer(DockerImageName.parse(MICROCKS_IMAGE)
                    .asCompatibleSubstituteFor("quay.io/microcks/microcks-uber"))
                    .withCreateContainerCmdModifier(cmd -> cmd.getHostConfig().withPortBindings(
                            new PortBinding(Ports.Binding.bindIp("127.0.0.1"), ExposedPort.tcp(8080)),
                            new PortBinding(Ports.Binding.bindIp("127.0.0.1"), ExposedPort.tcp(9090))))) {
                microcks.start();
                microcks.importAsMainArtifact(new File("openapi.yaml"));
                String endpoint = "http://host.testcontainers.internal:" + sut.port();
                TestResult result = microcks.testEndpoint(new TestRequest.Builder()
                        .serviceId(SERVICE + ":" + VERSION)
                        .runnerType(TestRunnerType.OPEN_API_SCHEMA)
                        .testEndpoint(endpoint)
                        .timeout(30000L)
                        .build());

                // The expected operation must appear in the runner output, or nothing was tested.
                assertTrue(result.getTestCaseResults().stream().anyMatch(c -> OPERATION.equals(c.getOperationName())),
                        "operation-absent: " + OPERATION + " is not in the runner output");

                // The runner's schema check: every operation passes, or the failure names the field.
                String failures = result.getTestCaseResults().stream()
                        .filter(c -> !c.isSuccess())
                        .map(TestCaseResult::getOperationName)
                        .collect(Collectors.joining(", "));
                assertTrue(result.isSuccess(), "schema-check: failed on " + failures + "; " + describe(result));
            }
        } finally {
            sut.stop();
        }
    }

    private static String describe(TestResult result) {
        return result.getTestCaseResults().stream()
                .flatMap(c -> c.getTestStepResults().stream())
                .filter(s -> !s.isSuccess())
                .map(s -> s.getMessage())
                .collect(Collectors.joining(" | "));
    }
}
