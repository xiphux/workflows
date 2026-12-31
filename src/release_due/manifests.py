"""Reads the parts of a package.json that a consumer's install acts on."""

import json

FIELDS = (
    "dependencies",
    "optionalDependencies",
    "peerDependencies",
    "engines",
    "exports",
    "bin",
)


def published(manifest: str) -> dict[str, str]:
    """Each published setting as "field name" -> value."""
    package = json.loads(manifest)
    settings: dict[str, str] = {}
    for field in FIELDS:
        value = package.get(field)
        if field in ("exports", "bin") or not isinstance(value, dict):
            if value is not None:
                settings[field] = json.dumps(value)
        else:
            settings |= {f"{field} {name}": str(setting) for name, setting in value.items()}
    return settings
