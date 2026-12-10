// Consumer request check for the Java rows.
// Usage: java -cp "LIB/*" RequestValidator.java [--open-request] SPEC METHOD PATH [JSON_BODY]
// Validates one request against the spec and exits 0 when it is valid, 1 when not.
// The library treats an open request schema as closed. --open-request ignores the
// additionalProperties rule, so unknown request fields are accepted as the spec intends.
import com.atlassian.oai.validator.OpenApiInteractionValidator;
import com.atlassian.oai.validator.model.SimpleRequest;
import com.atlassian.oai.validator.report.LevelResolver;
import com.atlassian.oai.validator.report.ValidationReport;
import java.util.Arrays;
import java.util.List;

public class RequestValidator {
    private static final String OPEN_REQUEST_FLAG = "--open-request";

    public static void main(String[] argv) {
        List<String> args = Arrays.stream(argv).filter(a -> !a.equals(OPEN_REQUEST_FLAG)).toList();
        var validator = OpenApiInteractionValidator.createForSpecificationUrl(args.get(0));
        if (argv.length != args.size()) {
            validator.withLevelResolver(LevelResolver.create()
                .withLevel("validation.schema.additionalProperties", ValidationReport.Level.IGNORE)
                .build());
        }
        var request = new SimpleRequest.Builder(args.get(1), args.get(2));
        if (args.size() > 3) {
            request.withContentType("application/json").withBody(args.get(3));
        }
        ValidationReport report = validator.build().validateRequest(request.build());
        if (report.hasErrors()) {
            report.getMessages().forEach(m -> System.out.println("invalid: " + m.getKey() + ": " + m.getMessage()));
            System.exit(1);
        }
        System.out.println("valid: " + args.get(1) + " " + args.get(2));
    }
}
