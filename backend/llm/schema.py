"""Turn a Pydantic model into one JSON Schema that every provider accepts.

Structured-output features differ between providers. The common subset is:
plain types, enums, nested objects, `additionalProperties: false`, and no
$ref indirection. Length and count limits (minLength, maxItems, ...) are not
supported by Anthropic structured outputs, so they are removed here and
enforced afterwards by Pydantic in llm.validation, identically for all providers.
"""

import copy
from typing import Any

from pydantic import BaseModel

UNSUPPORTED_KEYWORDS = {
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "pattern",
    "default",
}


def _inline_refs(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, dict):
        if "$ref" in node:
            name = node["$ref"].rsplit("/", 1)[-1]
            resolved = _inline_refs(copy.deepcopy(defs[name]), defs)
            # Keep sibling keys such as "description" next to the $ref.
            extras = {k: v for k, v in node.items() if k != "$ref"}
            return {**resolved, **_inline_refs(extras, defs)}
        return {k: _inline_refs(v, defs) for k, v in node.items() if k != "$defs"}
    if isinstance(node, list):
        return [_inline_refs(item, defs) for item in node]
    return node


def _clean(node: Any) -> Any:
    if isinstance(node, dict):
        cleaned = {}
        for key, value in node.items():
            if key == "properties":
                # Property *names* are data, not keywords: never filter them.
                cleaned[key] = {name: _clean(sub) for name, sub in value.items()}
            elif key not in UNSUPPORTED_KEYWORDS:
                cleaned[key] = _clean(value)
        if cleaned.get("type") == "object":
            cleaned["additionalProperties"] = False
            cleaned.setdefault("required", list(cleaned.get("properties", {})))
        return cleaned
    if isinstance(node, list):
        return [_clean(item) for item in node]
    return node


def structured_output_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    defs = schema.get("$defs", {})
    return _clean(_inline_refs(schema, defs))
