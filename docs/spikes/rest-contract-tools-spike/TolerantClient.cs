// Minimal C# consumer for the tolerance row.
// Usage: dotnet run TolerantClient.cs -- URL [--strict] [--prefer=example=NAME]
// The client was written against openapi.yaml, so Order knows id, sku and quantity.
// System.Text.Json ignores other fields by default. --strict sets
// JsonUnmappedMemberHandling.Disallow, which rejects them.
#:property JsonSerializerIsReflectionEnabledByDefault=true
#:property PublishAot=false
using System.Text.Json;
using System.Text.Json.Serialization;

var url = args[0];
var strict = args.Contains("--strict");
var prefer = args.FirstOrDefault(a => a.StartsWith("--prefer="))?["--prefer=".Length..];
var options = new JsonSerializerOptions
{
    PropertyNameCaseInsensitive = true,
    UnmappedMemberHandling = strict ? JsonUnmappedMemberHandling.Disallow : JsonUnmappedMemberHandling.Skip,
};

using var http = new HttpClient();
var request = new HttpRequestMessage(HttpMethod.Get, url);
if (prefer is not null) request.Headers.Add("Prefer", prefer);
var body = await (await http.SendAsync(request)).Content.ReadAsStringAsync();
try
{
    var order = JsonSerializer.Deserialize<Order>(body, options)!;
    Console.WriteLine($"ok: order {order.Id} x{order.Quantity} ({order.Sku})");
    return 0;
}
catch (JsonException e)
{
    Console.Error.WriteLine($"strict client rejects unknown field(s): {e.Message}");
    return 1;
}

record Order(string Id, string Sku, int Quantity);
