"""Upgrade old flow files to the current schema version.

Always load flows through `load_flow`: it migrates first, then validates the shape.

When the schema changes:
1. Bump SCHEMA_VERSION in schema.py.
2. Add a function here: MIGRATIONS[old_version] = upgrade_old_to_next (dict -> dict).
3. Add a test with an old file in tests/flow.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pipelens.flow.schema import SCHEMA_VERSION, Flow

Migration = Callable[[dict[str, Any]], dict[str, Any]]

# from_version -> function that returns the data at from_version + 1
MIGRATIONS: dict[int, Migration] = {}


class MigrationError(ValueError):
    pass


def migrate(data: dict[str, Any]) -> dict[str, Any]:
    version = data.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise MigrationError("Flow has no integer 'schema_version'.")
    if version > SCHEMA_VERSION:
        raise MigrationError(
            f"Flow uses schema version {version}, but this pipelens only knows up to {SCHEMA_VERSION}."
        )
    while version < SCHEMA_VERSION:
        step = MIGRATIONS.get(version)
        if step is None:
            raise MigrationError(f"No migration from schema version {version}.")
        data = step(dict(data))
        version += 1
        data["schema_version"] = version
    return data


def load_flow(data: dict[str, Any]) -> Flow:
    """Migrate + parse. Raises MigrationError or pydantic.ValidationError."""
    return Flow.model_validate(migrate(data))
