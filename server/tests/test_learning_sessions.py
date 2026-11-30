from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from app.config import SERVER_ROOT
from app.core.learning_rounds import LearningProgress
from app.db.models import Participant, SessionRound
from app.db.models import Session as Game
from app.db.session import get_engine
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.pg_support import MIGRATIONS, create_database
from tests.test_sessions import _client

MIGRATION = MIGRATIONS / "20261130000100_learning_sessions.sql"


def test_populated_supabase_upgrade(postgres_root: str) -> None:
    url = create_database(postgres_root, through="20261129000200_data_api_sql.sql")
    upgrade = MIGRATION.read_bytes()
    with psycopg.connect(url) as connection:
        connection.execute("""
            INSERT INTO users (id, device_id, display_name, friend_code, created_at)
            VALUES ('player', 'device', 'Tester', 'ABCDEF', now());
            INSERT INTO artifacts (id,name_en,name_zh_hant,aliases,theme,profile,clue_ladder,
                                   reveal,sources,corpus_version)
            VALUES ('object','Object','Object','[]','test','{}','[]','{}','[]','1');
            INSERT INTO sessions (id,user_id,artifact_id,status,round_no,max_rounds,
                                  clue_level,version,started_at)
            VALUES ('first','player','object','active',4,5,2,7,now()),
                   ('second','player','object','active',1,5,1,1,now());
            INSERT INTO messages (id,session_id,role,text,created_at)
            VALUES ('message','first','user','My earlier clue',now());
        """)
        connection.commit()
        with pytest.raises(psycopg.errors.RaiseException, match="overlapping active"):
            connection.execute(upgrade)  # type: ignore[arg-type]
        connection.rollback()
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("007",)
        assert connection.execute(
            "SELECT count(*) FROM sessions WHERE status='active'"
        ).fetchone() == (2,)
        connection.execute("UPDATE sessions SET status='ended' WHERE id='second'")
        connection.execute(upgrade)  # type: ignore[arg-type]
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("008",)
        assert connection.execute(
            "SELECT workflow_version,round_no,max_rounds,version FROM sessions WHERE id='first'"
        ).fetchone() == ("legacy", 4, 5, 7)
        assert connection.execute("SELECT text FROM messages WHERE id='message'").fetchone() == (
            "My earlier clue",
        )
        assert connection.execute("SELECT count(*) FROM session_rounds").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM participants").fetchone() == (0,)
        discovery_sql = MIGRATIONS / "20261130000200_session_discovery.sql"
        connection.execute(discovery_sql.read_bytes())  # type: ignore[arg-type]
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("009",)
        assert connection.execute("SELECT count(*) FROM session_discoveries").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM final_submissions").fetchone() == (0,)
        assert connection.execute("SELECT text FROM messages WHERE id='message'").fetchone() == (
            "My earlier clue",
        )

        connection.execute("""
            INSERT INTO events (id,session_id,user_id,type,payload,created_at)
            VALUES ('e2','first','player','legacy','{}','2026-01-02'),
                   ('e1','first','player','legacy','{}','2026-01-01')
        """)
        tutoring_sql = MIGRATIONS / "20261130000300_tutoring_memory.sql"
        connection.execute(tutoring_sql.read_bytes())  # type: ignore[arg-type]
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("010",)
        assert connection.execute(
            "SELECT id,sequence_no FROM events ORDER BY sequence_no"
        ).fetchall() == [("e1", 1), ("e2", 2)]
        assert connection.execute(
            "SELECT text,entry_type FROM messages WHERE id='message'"
        ).fetchone() == ("My earlier clue", None)
        assert connection.execute("SELECT count(*) FROM learner_assessments").fetchone() == (0,)
        assert connection.execute(
            "SELECT has_table_privilege('service_role','events','UPDATE')"
        ).fetchone() == (False,)
        corpus_sql = MIGRATIONS / "20261130000400_curated_retrieval.sql"
        connection.execute(corpus_sql.read_bytes())  # type: ignore[arg-type]
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("011",)
        assert connection.execute("SELECT count(*) FROM session_corpora").fetchone() == (0,)
        assert connection.execute("SELECT text FROM messages WHERE id='message'").fetchone() == (
            "My earlier clue",
        )


def test_round_snapshot_survives_reopen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    assert client.post("/v1/consent").status_code == 204
    started = client.post("/v1/sessions", json={}, headers={"Idempotency-Key": "original"})
    assert started.status_code == 201
    legacy_id = started.json()["id"]
    assert client.get("/v1/sessions/active").json()["id"] == legacy_id
    with Session(get_engine()) as db:
        legacy = db.get(Game, legacy_id)
        assert legacy is not None and legacy.workflow_version == "legacy"
        owner = legacy.user_id
        game = Game(
            id="study",
            user_id=owner,
            artifact_id=legacy.artifact_id,
            workflow_version="learning_v1",
            status="active",
            round_no=1,
            max_rounds=3,
            clue_level=1,
            version=1,
            started_at=datetime.now(UTC),
        )
        db.add(game)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        legacy.status = "ended"
        legacy.version += 1
        db.add(Participant(user_id=owner))
        db.flush()
        db.add(game)
        db.flush()
        db.add(SessionRound(session_id=game.id, user_id=owner, round_no=1, phase="opening_probes"))
        db.commit()

    with Session(get_engine()) as db:
        game = db.get_one(Game, "study")
        row = db.get_one(SessionRound, (game.id, game.round_no))
        participant = db.get_one(Participant, owner)
        assert participant.participant_id != owner
        assert row.progress() == LearningProgress()
        game.version += 1
        row.phase, row.level, row.turn_sequence = "discovery", "SOME_KNOWLEDGE", 1
        db.commit()

    with Session(get_engine()) as db:
        row = db.get_one(SessionRound, ("study", 1))
        assert row.progress() == LearningProgress().diagnose(2, "SOME_KNOWLEDGE")
        assert row.turn_sequence == 1
        row.photos = 6
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        assert db.scalar(select(SessionRound.photos)) == 0


@pytest.mark.sqlite_only
def test_legacy_sqlite_upgrade_preserves_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    config = Config(str(SERVER_ROOT / "alembic.ini"))
    assert client.post("/v1/consent").status_code == 204
    session_id = client.post("/v1/sessions", json={}, headers={"Idempotency-Key": "legacy"}).json()[
        "id"
    ]
    command.downgrade(config, "007")
    with get_engine().connect() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "007"
    command.upgrade(config, "head")
    assert client.get("/v1/sessions/active").json()["id"] == session_id
