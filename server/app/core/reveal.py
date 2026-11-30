from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.inventory import latest_score, scored_item
from app.api.schemas import ArtifactCard, Citation, Item, Reveal
from app.core.curated import assigned
from app.db.models import Artifact, ItemScore, SessionCorpus
from app.db.models import Item as ItemRow
from app.db.models import Session as SessionRow

CLOSING_REFLECTION = (
    "Which clue changed your thinking, and how does your final item express that idea?"
)


def build_reveal(db: Session, session: SessionRow, artifact: Artifact) -> Reveal:
    pin = db.get(SessionCorpus, session.id) if session.workflow_version == "learning_v1" else None
    if pin:
        artifact = assigned(db, session.id, artifact)
    scores = list(db.scalars(select(ItemScore).where(ItemScore.session_id == session.id)))
    best_item: Item | None = None
    if scores:
        best = max(scores, key=lambda score: score.aggregate)
        row = db.get(ItemRow, best.item_id)
        if row is not None:
            best_item = scored_item(db, row, latest_score(db, row.id))
    summary = ""
    if isinstance(artifact.reveal, dict):
        summary = str(artifact.reveal.get("summary", ""))
    sources = []
    if isinstance(artifact.sources, list):
        for source in artifact.sources:
            if isinstance(source, dict):
                sources.append(
                    Citation(title=str(source.get("title", "")), url=str(source.get("url", "")))
                )
    return Reveal(
        artifact=ArtifactCard(
            name=artifact.name_en,
            theme=artifact.theme,
            summary=summary,
            image_url=f"/v1/artifacts/{pin.target_revision if pin else artifact.id}/image",
            sources=sources,
            difficulty=None
            if session.workflow_version == "learning_v1"
            else "easy"
            if artifact.difficulty == "easy"
            else "hard",
        ),
        best_item=best_item,
        rounds_used=session.round_no
        if session.workflow_version == "learning_v1"
        else max(session.round_no - 1, 1),
    )
