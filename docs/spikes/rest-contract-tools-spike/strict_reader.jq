# Strict variant of tolerant_reader.jq for the tolerance row.
# Usage: jq -e -f strict_reader.jq order.json
# The reader rejects any field outside id, sku and quantity.
del(.id, .sku, .quantity)
| if length == 0 then . else error("strict reader rejects unknown field(s): " + (keys | join(","))) end
