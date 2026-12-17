"""Session locks survive commits, including Alembic autocommit blocks."""

from collections.abc import Generator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from alembic.util import CommandError
from filelock import FileLock, Timeout
from sqlalchemy import Connection, Integer, event, outparam, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import ConnectionPoolEntry

_BUSY = "Another post-deploy runner holds the migration lock"
_LOST = "Lost the post-deploy session lock"
_LOCKED = "alembic_post_deploy.session_lock"


def _discard_locked_session(driver: object, entry: ConnectionPoolEntry) -> None:
    """A step may call op.get_bind().close() before exclusive() can release."""
    if entry.info.pop(_LOCKED, False) and driver is not None:
        entry.invalidate()


@contextmanager
def _sqlite(connection: Connection, schema: str | None) -> Generator[None]:
    # Attached databases can be shared by applications with different main files.
    namespace = (schema or "main").casefold()
    paths = connection.exec_driver_sql("PRAGMA database_list")
    path = next((row[2] for row in paths if row[1].casefold() == namespace), None)
    if not path:
        raise CommandError("Post-deploy requires a file-backed SQLite database")
    lock = FileLock(f"{Path(path).resolve()}.alembic-pd.lock", timeout=0)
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
        result = connection.scalar(text(query), {"name": name})
        if result is None:
            raise CommandError(f"{dialect} session lock request returned NULL")
        return result == 1
    if dialect == "mssql":
        proc = "sp_releaseapplock" if release else "sp_getapplock"
        options = "" if release else ", @LockMode='Exclusive', @LockTimeout=0"
        sql = f"""DECLARE @rc int, @nocount int = @@OPTIONS & 512;
            SET NOCOUNT ON;
            EXEC @rc = {proc} @Resource=:name, @LockOwner='Session'{options};
            IF @nocount = 0 SET NOCOUNT OFF;
            SELECT @rc"""
        result = connection.scalar(text(sql), {"name": name})
        if result not in (-1, 0, 1):
            raise CommandError(f"SQL Server {proc} failed with code {result}")
        return result in (0, 1)
    if dialect == "oracle":
        # User-assigned IDs are 0..1073741823. ALLOCATE_UNIQUE commits implicitly.
        key = int(name[:8], 16) % (1 << 30)
        call = "RELEASE(:key)" if release else "REQUEST(:key, 6, 0, FALSE)"
        statement = text(f"BEGIN :rc := DBMS_LOCK.{call}; END;")
        output = connection.execute(statement.bindparams(outparam("rc", Integer())), {"key": key})
        result = getattr(output, "out_parameters", {})["rc"]
        if result not in (0, 1):
            raise CommandError(f"Oracle DBMS_LOCK failed with code {result}")
        return result == 0
    raise CommandError(f"No post-deploy lock for {dialect}")


@contextmanager
def exclusive(connection: Connection, schema: str | None) -> Generator[None]:
    """Never return a possibly locked physical session to the pool."""
    session = connection.connection

    def session_lost() -> bool:
        return connection.closed or connection.invalidated or connection.connection is not session

    if connection.dialect.name == "sqlite":
        with _sqlite(connection, schema):
            yield
        if session_lost():
            raise CommandError(_LOST)
        return
    namespace = schema or connection.dialect.default_schema_name
    name = sha256(f"alembic_post_deploy/{namespace}".encode()).hexdigest()
    # Invalidate on premature check-in. Detaching up front breaks SQLAlchemy's
    # isolation-level reset callbacks during Alembic autocommit blocks.
    pool = connection.engine.pool
    if not event.contains(pool, "checkin", _discard_locked_session):
        event.listen(pool, "checkin", _discard_locked_session)
    if session.info.get(_LOCKED):
        raise CommandError(_BUSY)
    session.info[_LOCKED] = True
    try:
        acquired = _request(connection, name, release=False)
    except BaseException as exc:
        if not session_lost():
            connection.invalidate()
        if isinstance(exc, DBAPIError):
            raise CommandError("Cannot acquire migration lock. Check database privileges.") from exc
        raise
    if not acquired:
        session.info.pop(_LOCKED)
        raise CommandError(_BUSY)
    try:
        yield
    finally:
        if not session_lost():
            try:
                connection.rollback()
                if not _request(connection, name, release=True):
                    raise CommandError(_LOST)
                connection.commit()
                session.info.pop(_LOCKED)
            except BaseException:
                if not session_lost():
                    connection.invalidate()
                raise
    # Preserve an exception raised inside the critical section, but never
    # report successful completion when we lost the session.
    if session_lost():
        raise CommandError(_LOST)
