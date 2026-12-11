# Language-neutral consumer for the tolerance row.
# Usage: jq -e -f tolerant_reader.jq order.json
# The reader was written against openapi.yaml, so it knows id, sku and quantity.
# It keeps those fields and ignores the rest.
{id, sku, quantity}
