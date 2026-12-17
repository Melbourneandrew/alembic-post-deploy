"""Cross-application lock scoping, including attached SQLite files."""

from pathlib import Path

import pytest
from alembic.util import CommandError
from sqlalchemy import create_engine

from alembic_post_deploy.locking import exclusive


def test_attached_file_contends_with_main(tmp_path: Path) -> None:
    path = tmp_path / "shared.db"
    main = create_engine(f"sqlite:///{path}")
    other = create_engine(f"sqlite:///{tmp_path / 'other.db'}")
    with main.connect() as owner, other.connect() as contender:
        contender.exec_driver_sql("ATTACH DATABASE ? AS ledger", (str(path),))
        with exclusive(owner, None):
            owner.commit()
            with exclusive(contender, "main"):
                contender.rollback()
            with (
                pytest.raises(CommandError, match="Another post-deploy"),
                exclusive(contender, "LEDGER"),
            ):
                pytest.fail("The same file must be protected across aliases")
        with exclusive(contender, "ledger"):
            contender.commit()
    main.dispose()
    other.dispose()


def test_memory_or_unknown_namespace_fails_closed() -> None:
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        for schema in (None, "unknown"):
            with pytest.raises(CommandError, match="file-backed"), exclusive(connection, schema):
                pytest.fail("No file was available to lock")
    engine.dispose()
