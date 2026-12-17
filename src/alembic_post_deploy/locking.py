"""Session locks survive commits, including Alembic autocommit blocks."""

from collections.abc import Generator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from alembic.util import CommandError
from filelock import FileLock, Timeout
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

_BUSY = "Another post-deploy runner holds the migration lock"


@contextmanager
def _sqlite(connection: Connection) -> Generator[None]:
    path = connection.exec_driver_sql("PRAGMA database_list").first()
    if not path or not path[2]:
        raise CommandError("Post-deploy requires a file-backed SQLite database")
    lock = FileLock(f"{Path(path[2]).resolve()}.alembic-pd.lock", timeout=0)
    try:
        lock.acquire()
    except Timeout as exc:
        raise CommandError(_BUSY) from exc
    try:
        yield
    finally:
        lock.release()


def _request(connection: Connection, name: str, *, release: bool) -> bool:
    dialect = connection.dialect.name
    if dialect == "postgresql":
        key = int.from_bytes(bytes.fromhex(name)[:8], signed=True)
        function = "pg_advisory_unlock" if release else "pg_try_advisory_lock"
        return bool(connection.scalar(text(f"SELECT {function}(:key)"), {"key": key}))
    if dialect in {"mysql", "mariadb"}:
        query = "SELECT RELEASE_LOCK(:name)" if release else "SELECT GET_LOCK(:name, 0)"
        return connection.scalar(text(query), {"name": name}) == 1
    if dialect == "mssql":
        proc = "sp_releaseapplock" if release else "sp_getapplock"
        options = "" if release else ", @LockMode='Exclusive', @LockTimeout=0"
        sql = f"""SET NOCOUNT ON; DECLARE @rc int;
            EXEC @rc = {proc} @Resource=:name, @LockOwner='Session'{options};
            SELECT @rc"""
        return connection.scalar(text(sql), {"name": name}) in (0, 1)
    if dialect == "oracle":
        # User-assigned IDs are 0..1073741823. ALLOCATE_UNIQUE commits implicitly.
        key = int(name[:8], 16) % (1 << 30)
        call = "RELEASE(:key)" if release else "REQUEST(:key, 6, 0, FALSE)"
        result = text(f"BEGIN :rc := DBMS_LOCK.{call}; END;")
        from sqlalchemy import Integer, outparam

        output = connection.execute(result.bindparams(outparam("rc", Integer())), {"key": key})
        return getattr(output, "out_parameters", {})["rc"] == 0
    raise CommandError(f"No post-deploy lock for {dialect}")


@contextmanager
def exclusive(connection: Connection, schema: str | None) -> Generator[None]:
    """Never return a possibly locked physical session to the pool."""
    if connection.dialect.name == "sqlite":
        with _sqlite(connection):
            yield
        return
    namespace = schema or connection.dialect.default_schema_name
    name = sha256(f"alembic_post_deploy/{namespace}".encode()).hexdigest()
    try:
        acquired = _request(connection, name, release=False)
    except DBAPIError as exc:
        connection.invalidate()
        raise CommandError("Cannot acquire migration lock. Check database privileges.") from exc
    if not acquired:
        raise CommandError(_BUSY)
    try:
        yield
    finally:
        if not connection.invalidated and not connection.closed:
            try:
                connection.rollback()
                if not _request(connection, name, release=True):
                    raise CommandError("Lost the post-deploy session lock")
                connection.commit()
            except BaseException:
                connection.invalidate()
                raise
