"""Small shared subset of JSON Schema for discovery and runtime validation."""
import math


def obj(**fields):
    required = [key for key in fields if not key.endswith("_")]
    return dict(type="object", required=required, additionalProperties=False,
                properties={key.removesuffix("_"): value for key, value in fields.items()})


def text(size=200, description=""):
    return dict(type="string", minLength=1, maxLength=size, description=description)


def number(lo, hi, kind="integer"):
    return dict(type=kind, minimum=lo, maximum=hi)


def array(items, limit=100, minimum=1):
    return dict(type="array", minItems=minimum, maxItems=limit, items=items)


def check(value, spec, path="input"):
    kind = spec["type"]
    if kind == "object" and isinstance(value, dict):
        for key in spec["required"]:
            if key not in value:
                raise ValueError(f"{path}.{key} is required")
        for key, item in value.items():
            if key not in spec["properties"]:
                raise ValueError(f"Unknown field in {path}")
            check(item, spec["properties"][key], f"{path}.{key}")
        return
    if kind == "string" and isinstance(value, str):
        if not value.strip() or len(value) > spec["maxLength"]:
            raise ValueError(f"{path} needs 1 to {spec['maxLength']} characters")
        if any(ord(c) < 32 and c not in "\r\n\t" or 0xd800 <= ord(c) <= 0xdfff for c in value):
            raise ValueError(f"Invalid text in {path}")
        return
    if kind == "array" and isinstance(value, list):
        if not spec["minItems"] <= len(value) <= spec["maxItems"]:
            raise ValueError(f"{path} needs {spec['minItems']} to {spec['maxItems']} items")
        for i, item in enumerate(value):
            check(item, spec["items"], f"{path}[{i}]")
        return
    if kind in ("integer", "number"):
        if type(value) is int or (kind == "number" and type(value) is float and math.isfinite(value)):
            if spec["minimum"] <= value <= spec["maximum"]:
                return
            raise ValueError(f"{path} must be between {spec['minimum']} and {spec['maximum']}")
    raise ValueError(f"{path} must be {kind}")
