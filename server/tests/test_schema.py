import sqlite3

import pytest
from alembic import command
from alembic.config import Config
from app.config import SERVER_ROOT, reset_settings
from app.db.session import get_engine, reset_engine
from app.storage.artifact_images import load_artifact_image, save_artifact_image
from app.storage.store import LocalBlobStore
from sqlalchemy import text

EXPECTED = {
    "track_assignments",
    "corpus_revisions",
    "corpus_publications",
    "session_corpora",
    "learner_assessments",
    "learning_actions",
    "agent_decisions",
    "session_discoveries",
    "final_submissions",
    "participants",
    "session_rounds",
    "users",
    "artifacts",
    "sessions",
    "turns",
    "items",
    "item_scores",
    "messages",
    "clues",
    "guesses",
    "events",
    "inventory_snapshots",
    "trades",
    "ai_calls",
    "safety_rejections",
    "score_cache",
}


@pytest.mark.sqlite_only
def test_migration_creates_model_tables(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    database = tmp_path / "mobiclues.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    reset_settings()
    reset_engine()
    command.upgrade(Config(str(SERVER_ROOT / "alembic.ini")), "head")
    with get_engine().connect() as connection:
        rows = connection.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table'")
        ).scalars()
        names = set()
        for name in rows:
            if name != "alembic_version" and not name.startswith("sqlite_"):
                names.add(name)
        foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar()
    assert names == EXPECTED
    assert foreign_keys == 1
    reset_engine()
    reset_settings()


@pytest.mark.sqlite_only
def test_an_existing_database_gains_columns_without_dropping_users(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    database = tmp_path / "legacy.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    reset_settings()
    reset_engine()
    setup = sqlite3.connect(database)
    setup.executescript(
        """
        CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL);
        INSERT INTO alembic_version VALUES ('001');
        CREATE TABLE users (
            id VARCHAR(36) NOT NULL PRIMARY KEY,
            device_id VARCHAR(64) NOT NULL UNIQUE,
            display_name VARCHAR(80) NOT NULL,
            friend_code VARCHAR(6) NOT NULL UNIQUE,
            consented_at DATETIME,
            created_at DATETIME NOT NULL,
            role VARCHAR(16) DEFAULT 'user' NOT NULL
        );
        INSERT INTO users VALUES (
            'user-1', 'device-1', 'Ada', 'AB2345', NULL, '2026-11-20', 'user'
        );
        CREATE TABLE sessions (
            id VARCHAR(36) NOT NULL PRIMARY KEY,
            user_id VARCHAR(36) NOT NULL REFERENCES users(id)
        );
        INSERT INTO sessions VALUES ('session-1', 'user-1');
        CREATE TABLE _alembic_tmp_users (id VARCHAR(36) PRIMARY KEY);
        CREATE TABLE artifacts (
            id VARCHAR(80) NOT NULL PRIMARY KEY,
            name_en VARCHAR(120) NOT NULL,
            name_zh_hant VARCHAR(120) NOT NULL,
            aliases JSON NOT NULL,
            theme VARCHAR(40) NOT NULL,
            profile JSON NOT NULL,
            clue_ladder JSON NOT NULL,
            reveal JSON NOT NULL,
            sources JSON NOT NULL,
            corpus_version VARCHAR(16) NOT NULL
        );
        """
    )
    setup.close()
    # This partial historical schema exercises the user-column upgrade through 007.
    command.upgrade(Config(str(SERVER_ROOT / "alembic.ini")), "007")
    with get_engine().connect() as connection:
        listed = connection.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table'")
        ).scalars()
        tables = set(listed)
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        kept = connection.execute(text("SELECT display_name, role, password_hash FROM users")).one()
        status = connection.execute(text("SELECT status FROM artifacts")).scalar()
    assert "_alembic_tmp_users" not in tables
    assert version == "007"
    assert kept == ("Ada", "user", None)
    assert status is None
    reset_engine()
    reset_settings()


@pytest.mark.sqlite_only
def test_an_old_message_can_leave_the_expedition_blank(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    database = tmp_path / "chat.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    reset_settings()
    reset_engine()
    setup = sqlite3.connect(database)
    setup.executescript(
        """
        CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL);
        INSERT INTO alembic_version VALUES ('002');
        CREATE TABLE messages (
            id VARCHAR(36) NOT NULL PRIMARY KEY,
            session_id VARCHAR(36) NOT NULL,
            turn_id VARCHAR(36),
            role VARCHAR(16) NOT NULL,
            agent VARCHAR(16),
            text TEXT NOT NULL,
            attachment_item_id VARCHAR(36),
            created_at DATETIME NOT NULL
        );
        """
    )
    setup.close()
    command.upgrade(Config(str(SERVER_ROOT / "alembic.ini")), "003")
    with get_engine().begin() as connection:
        connection.execute(
            text(
                "INSERT INTO messages (id, session_id, turn_id, role, text, created_at) "
                "VALUES ('msg-1', NULL, NULL, 'user', 'What is this?', '2026-11-22')"
            )
        )
        blank = connection.execute(text("SELECT session_id FROM messages")).scalar()
    assert blank is None
    reset_engine()
    reset_settings()


def test_artifact_pictures_come_only_from_the_blob_store(tmp_path) -> None:
    store = LocalBlobStore(tmp_path / "blobs")
    save_artifact_image(store, "tiffin-carrier", b"generated")
    assert (tmp_path / "blobs" / "artifacts" / "tiffin-carrier.jpg").is_file()
    assert load_artifact_image(store, "tiffin-carrier") == b"generated"
    # No pictures ship with the server: an empty store has none, even for a corpus artifact.
    assert load_artifact_image(LocalBlobStore(tmp_path / "empty"), "tiffin-carrier") is None
