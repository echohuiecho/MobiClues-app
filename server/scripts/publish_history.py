"""Import the supplied History sources and reveal assets, then publish their Qdrant revisions."""

import io

import yaml
from app.config import SERVER_ROOT, get_settings
from app.core.curated import publish
from app.corpus import CorpusArtifact
from app.db.models import Artifact
from app.db.session import get_engine
from app.storage.artifact_images import save_artifact_image
from app.storage.store import get_blob_store
from PIL import Image
from sqlalchemy.orm import Session

from scripts.seed import upgrade_database, write_artifact

ROOT = SERVER_ROOT / "corpus" / "sources" / "history"
BOOK = "Neil MacGregor, A History of the World in 100 Objects"
PUBLISHER = "https://www.penguin.co.uk/books/180195/a-history-of-the-world-in-100-objects-by-macgregor-neil/9780241951774"


def materials() -> list[tuple[CorpusArtifact, str, bytes]]:
    targets = []
    for entry in yaml.safe_load((ROOT / "targets.yaml").read_text("utf-8")):
        name = entry["name"]["en"]
        source = f"{BOOK}, chapter {entry['chapter']}"
        # The three examples are qualitative anchors; educator scores can be added after review.
        artifact = CorpusArtifact.model_validate(
            {
                **entry,
                "theme": "history",
                "clue_ladder": [entry["opening_riddle"]],
                "calibration": [{"item": item, "expected": {}} for item in entry["examples"]],
                "probe_hints": [],
                "sources": [{"title": source, "url": PUBLISHER, "accessed": "2026-11-30"}],
                "reveal": {
                    "summary": entry["summary"].strip(),
                    "image": f"artifacts/{entry['id']}.jpg",
                    "licence": f"Source supplied by project owner: {source}.",
                },
            }
        )
        text = (ROOT / entry["reading"]).read_text("utf-8")
        with Image.open(ROOT / "reveals" / f"{name}.png") as original:
            jpeg = io.BytesIO()
            original.convert("RGB").save(jpeg, format="JPEG", quality=get_settings().jpeg_quality)
        targets.append((artifact, text, jpeg.getvalue()))
    return targets


def main() -> None:
    upgrade_database()
    for artifact, text, image in materials():
        with Session(get_engine()) as db:
            current = db.get(Artifact, artifact.id)
            if current is None:
                db.rollback()
                save_artifact_image(get_blob_store(), artifact.id, image)
                current = write_artifact(db, artifact)
                current.status = "draft"
                current.reveal = current.reveal | {"reading_text": text}
                db.commit()
            elif current.theme != "history":
                raise ValueError(f"Existing artifact has a different track: {artifact.id}")
            publication = publish(db, current, get_settings())
            print(f"{artifact.name.en}: {publication.id}")


if __name__ == "__main__":
    main()
