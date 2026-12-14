// Consumer request check for the C# rows.
// Usage: dotnet run RequestValidator.cs -- SPEC METHOD PATH [JSON_BODY]
// Validates one request against the spec and exits 0 when it is valid, 1 when not.
// Microsoft.OpenApi reads the spec and finds the operation. JsonSchema.Net checks the body
// against the operation's request schema, which follows the spec: an open schema accepts
// unknown fields.
#:package Microsoft.OpenApi@3.11.1
#:package Microsoft.OpenApi.YamlReader@3.11.1
#:package JsonSchema.Net@9.7.1
using System.Text.Json;
using System.Text.RegularExpressions;
using Json.Schema;
using Microsoft.OpenApi;
using Microsoft.OpenApi.Reader;

var settings = new OpenApiReaderSettings();
settings.AddYamlReader();
var read = await OpenApiDocument.LoadAsync(args[0], settings);
var document = read.Document!;
var method = new HttpMethod(args[1]);
var path = args[2];
var body = args.Length > 3 ? args[3] : null;

var operation = document.Paths
    .Where(p => Regex.IsMatch(path, "^" + Regex.Replace(Regex.Escape(p.Key), @"\\\{[^}]+\}", "[^/]+") + "$"))
    .Select(p => p.Value.Operations?.GetValueOrDefault(method))
    .FirstOrDefault(o => o is not null);
if (operation is null)
{
    Console.WriteLine($"invalid: operation not allowed: {method} {path}");
    return 1;
}

var requestBody = operation.RequestBody;
if (requestBody is null)
{
    Console.WriteLine($"valid: {method} {path}");
    return 0;
}
if (body is null)
{
    Console.WriteLine("invalid: request body is required");
    return 1;
}

var json = new StringWriter();
var writer = new OpenApiJsonWriter(json, new OpenApiJsonWriterSettings { InlineLocalReferences = true });
requestBody.Content!["application/json"].Schema!.SerializeAsV31(writer);
var schema = JsonSchema.FromText(json.ToString());
var result = schema.Evaluate(JsonDocument.Parse(body).RootElement, new EvaluationOptions { OutputFormat = OutputFormat.List });
if (!result.IsValid)
{
    foreach (var detail in (result.Details ?? []).Where(d => d.Errors is not null))
        foreach (var (keyword, message) in detail.Errors!)
            Console.WriteLine($"invalid: {keyword}: {message}");
    return 1;
}
Console.WriteLine($"valid: {method} {path}");
return 0;
