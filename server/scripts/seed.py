from alembic import command
from alembic.config import Config
from app.config import SERVER_ROOT
from app.corpus import CorpusArtifact, load_corpus
from app.db.models import Artifact, ScoreCache
from app.db.session import get_engine
from sqlalchemy import delete
from sqlalchemy.orm import Session


def upgrade_database() -> None:
    command.upgrade(Config(str(SERVER_ROOT / "alembic.ini")), "head")


def write_artifact(session: Session, artifact: CorpusArtifact) -> None:
    profile = artifact.profile | {
        "calibration": [item.model_dump() for item in artifact.calibration],
        "probe_hints": artifact.probe_hints,
    }
    reveal = artifact.reveal.model_dump()
    row = session.get(Artifact, artifact.id)
    if row is None:
        row = Artifact(id=artifact.id)
        session.add(row)
    elif row.profile != profile or row.clue_ladder != artifact.clue_ladder or row.reveal != reveal:
        session.execute(delete(ScoreCache).where(ScoreCache.artifact_id == artifact.id))
    row.name_en = artifact.name.en
    row.name_zh_hant = artifact.name.zh_hant
    row.aliases = artifact.aliases
    row.theme = artifact.theme
    row.difficulty = artifact.difficulty
    row.profile = profile
    row.clue_ladder = artifact.clue_ladder
    row.reveal = reveal
    row.sources = [source.model_dump() for source in artifact.sources]
    row.corpus_version = "2"
    row.status = "published"


def seed() -> int:
    upgrade_database()
    artifacts = load_corpus()
    with Session(get_engine()) as session:
        for artifact in artifacts:
            write_artifact(session, artifact)
        session.commit()
    return len(artifacts)


def main() -> None:
    count = seed()
    print(f"seeded {count} artifacts")


if __name__ == "__main__":
    main()
