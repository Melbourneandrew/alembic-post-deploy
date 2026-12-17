"""Completion records bound to the caller's connection and transaction."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from alembic.util import CommandError
from sqlalchemy import Column, Connection, DateTime, MetaData, String, Table, func, inspect, select

from .planner import POST_DEPLOY

TABLE_NAME: Final = POST_DEPLOY.table_name


class _Origin(StrEnum):
    IMPORTED = "imported"
    BASELINE = "baseline"
    EXECUTED = "executed"


def _table(schema: str | None, table_name: str) -> Table:
    return Table(
        table_name,
        MetaData(schema=schema),
        Column("revision_id", String(255), primary_key=True),
        Column("origin", String(16), nullable=False),
        Column("completed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    )


def _validate(connection: Connection, schema: str | None, name: str) -> None:
    # A typo must not turn downgrade invalidation into DELETE on a legacy table.
    columns = {c["name"] for c in inspect(connection).get_columns(name, schema=schema)}
    if not {"revision_id", "origin", "completed_at"} <= columns:
        raise CommandError(f"Incompatible completion table {name}. Import into a separate ledger.")


def initialize(connection: Connection, schema: str | None, *, table_name: str = TABLE_NAME) -> None:
    """Create an empty ledger on adoption. Never infer historical completion."""
    _table(schema, table_name).create(connection, checkfirst=True)
    _validate(connection, schema, table_name)


def recorded(
    connection: Connection,
    schema: str | None,
    *,
    allow_missing: bool = False,
    table_name: str = TABLE_NAME,
) -> frozenset[str]:
    """Read completion history without silently recreating a missing table."""
    if not inspect(connection).has_table(table_name, schema=schema):
        raise CommandError(
            f"Missing {table_name} table. Check setup or restore completion history."
        )
    _validate(connection, schema, table_name)
    table = _table(schema, table_name)
    return frozenset(connection.scalars(select(table.c.revision_id)))


def record(
    connection: Connection,
    schema: str | None,
    revision: str,
    *,
    baseline: bool,
    table_name: str = TABLE_NAME,
) -> None:
    """Insert one record. Duplicate completion is an error."""
    origin = _Origin.BASELINE if baseline else _Origin.EXECUTED
    connection.execute(
        _table(schema, table_name).insert().values(revision_id=revision, origin=origin.value)
    )


def invalidate(
    connection: Connection,
    schema: str | None,
    revisions: tuple[str, ...],
    *,
    table_name: str = TABLE_NAME,
) -> None:
    """Forget only downgraded revisions, tolerating databases predating installation."""
    if revisions and inspect(connection).has_table(table_name, schema=schema):
        _validate(connection, schema, table_name)
        table = _table(schema, table_name)
        connection.execute(table.delete().where(table.c.revision_id.in_(revisions)))


@dataclass(frozen=True, slots=True)
class Source:
    table: str
    column: str
    schema: str | None


def read_source(connection: Connection, source: Source) -> frozenset[str]:
    """Read an explicitly selected column. Source rows must all attest completion."""
    table = Table(
        source.table, MetaData(), schema=source.schema, autoload_with=connection, resolve_fks=False
    )
    if source.column not in table.c:
        raise CommandError(f"Missing revision column {source.column}")
    ids: set[str] = set()
    for value in connection.scalars(select(table.c[source.column])):
        if not isinstance(value, str) or not value.strip():
            raise CommandError("Expected nonempty string revision IDs")
        ids.add(value)
    return frozenset(ids)


def import_completed(
    connection: Connection, schema: str | None, table_name: str, ids: tuple[str, ...]
) -> None:
    if ids:
        connection.execute(
            _table(schema, table_name).insert(),
            [{"revision_id": rev, "origin": _Origin.IMPORTED.value} for rev in ids],
        )
