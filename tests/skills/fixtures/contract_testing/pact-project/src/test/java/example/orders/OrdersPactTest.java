package example.orders;

import au.com.dius.pact.consumer.junit5.PactConsumerTestExt;
import org.junit.jupiter.api.extension.ExtendWith;

/** A consumer that already verifies its contract with Pact. */
@ExtendWith(PactConsumerTestExt.class)
class OrdersPactTest {
}
