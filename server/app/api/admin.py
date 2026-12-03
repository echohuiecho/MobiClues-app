import time
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.author import draft_artifact
from app.agents.schemas import ArtifactDraft
from app.api.deps import get_db, require_admin
from app.api.errors import PROBLEM_RESPONSES, APIError
from app.api.schemas import Difficulty, PlayerCreate
from app.api.schemas import User as PublicUser
from app.config import get_settings
from app.core import curated
from app.core.budget import ensure_budget
from app.core.ids import uuid7
from app.core.image_link import fetch_public_image
from app.core.orchestrator import EmptyFinder
from app.core.pedagogy import DisclosureRules, Pedagogy, guide_for
from app.core.players import provision_player, public_user
from app.core.supabase_auth import AuthClaims, get_auth
from app.core.teaching_annotations import TeachingTag, teaching_annotations
from app.corpus import folded
from app.db.models import (
    AICall,
    Artifact,
    CorpusPublication,
    CorpusRevision,
    ItemScore,
    ScoreCache,
    TrackAssignment,
    User,
)
from app.db.models import Session as SessionRow
from app.providers.corpus_vectors import point_id
from app.providers.registry import llm_for
from app.safety.faces import FaceFinder, reject_faces
from app.safety.images import open_image, reencode_jpeg
from app.storage.artifact_images import (
    delete_artifact_image,
    has_artifact_image,
    safe_artifact_id,
    save_artifact_image,
)
from app.storage.store import get_blob_store

router = APIRouter(responses=PROBLEM_RESPONSES)


@router.get("/v1/admin/sessions/{session_id}/teaching-annotations")
def session_teaching_annotations(
    session_id: str,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, list[TeachingTag]]:
    """Inline teaching tags keyed by chat message ID for an educator's own learning session."""
    game = db.get(SessionRow, session_id)
    if (
        game is None
        or game.user_id != user.id
        or game.workflow_version != "learning_v1"
        or game.deleted_at
    ):
        raise APIError(404, "VALIDATION_ERROR", "Learning session not found")
    return teaching_annotations(db, session_id)


class AssignmentTarget(BaseModel):
    artifact_id: str
    name: str


class AssignmentChoice(BaseModel):
    fixed_artifact_id: str | None


class TrackSettings(AssignmentChoice):
    track: str
    targets: list[AssignmentTarget]


@router.get("/v1/admin/learning-tracks", response_model=list[TrackSettings])
def track_settings(
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TrackSettings]:
    """Published target choices and the effective assignment policy for each track."""
    fixed = {row.track: row.artifact_id for row in db.scalars(select(TrackAssignment))}
    tracks: dict[str, TrackSettings] = {}
    for revision in curated.published(db):
        track = tracks.setdefault(
            revision.track, TrackSettings(track=revision.track, fixed_artifact_id=None, targets=[])
        )
        track.targets.append(
            AssignmentTarget(artifact_id=revision.artifact_id, name=revision.document["name_en"])
        )
        if fixed.get(revision.track) == revision.artifact_id:
            track.fixed_artifact_id = revision.artifact_id
    return [tracks[key] for key in sorted(tracks)]


@router.put("/v1/admin/learning-tracks/{track}/assignment", status_code=204)
def set_track_assignment(
    track: str,
    choice: AssignmentChoice,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Set the target for future sessions, or clear it for automatic assignment."""
    published = curated.published(db, track)
    if not published:
        raise APIError(404, "VALIDATION_ERROR", "Learning track not found")
    if choice.fixed_artifact_id is None:
        db.execute(delete(TrackAssignment).where(TrackAssignment.track == track))
    else:
        if not any(row.artifact_id == choice.fixed_artifact_id for row in published):
            raise APIError(422, "VALIDATION_ERROR", "Choose a published target from this track")
        statement = insert(TrackAssignment).values(
            track=track, artifact_id=choice.fixed_artifact_id
        )
        db.execute(
            statement.on_conflict_do_update(
                index_elements=["track"], set_={"artifact_id": statement.excluded.artifact_id}
            )
        )
    db.commit()


@router.post("/v1/admin/users", response_model=PublicUser, status_code=201)
def create_player(
    body: PlayerCreate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> PublicUser:
    """Create a learner account in Supabase Auth (email confirmed) and in MobiClues. Admins only.

    A taken email is rejected. The player then signs in on the phone with that email and password.
    """
    del admin
    email = body.email.strip().lower()
    name = body.display_name.strip()[:80]
    user_id = get_auth().create_user(
        email=email, password=body.password, display_name=name, role="player"
    )
    row = provision_player(
        db, AuthClaims(user_id=user_id, email=email, display_name=name, app_role="player")
    )
    return public_user(row)


THEMES = {"history", "food-culture", "street-life", "festivals-and-rituals", "craft-and-trade"}


class SourceIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    url: str = Field(min_length=8, max_length=400)


class CalibrationIn(BaseModel):
    item: str = Field(min_length=1, max_length=80)
    expected: dict[str, float]


class ArtifactCreate(BaseModel):
    criteria: str = Field(min_length=1, max_length=600)
    theme: str | None = Field(default=None, max_length=40, title="Learning track")
    difficulty: Difficulty = "hard"
    sources: list[SourceIn] = Field(default_factory=list, max_length=6)


class AdminArtifact(BaseModel):
    pedagogy: Pedagogy | None = None
    reading_text: str = ""
    indexed_revision: str | None = None
    id: str
    name_en: str
    name_zh_hant: str
    aliases: list[str]
    theme: str = Field(title="Learning track")
    difficulty: Difficulty = "hard"
    profile: dict[str, list[str]]
    clue_ladder: list[str]
    calibration: list[CalibrationIn]
    probe_hints: list[str]
    summary: str
    sources: list[SourceIn]
    status: Literal["draft", "published"]
    has_image: bool
    image_prompt: str | None = None


class ArtifactPatch(BaseModel):
    pedagogy: Pedagogy | None = None
    reading_text: str | None = Field(default=None, max_length=40000)
    name_en: str | None = Field(default=None, max_length=120)
    name_zh_hant: str | None = Field(default=None, max_length=120)
    aliases: list[str] | None = None
    theme: str | None = Field(default=None, max_length=40, title="Learning track")
    difficulty: Difficulty | None = None
    profile: dict[str, list[str]] | None = None
    clue_ladder: list[str] | None = None
    calibration: list[CalibrationIn] | None = None
    probe_hints: list[str] | None = None
    summary: str | None = None
    sources: list[SourceIn] | None = None
    image_prompt: str | None = Field(default=None, max_length=400)


class ImageLink(BaseModel):
    url: str = Field(min_length=8, max_length=400)


def _now() -> datetime:
    return datetime.now(UTC)


def _summary(reveal: object) -> str:
    if isinstance(reveal, dict):
        return str(reveal.get("summary", ""))
    return ""


def _lists(raw: object) -> dict[str, list[str]]:
    if not isinstance(raw, dict):
        return {}
    kept: dict[str, list[str]] = {}
    for key, value in raw.items():
        if key in {"calibration", "probe_hints"} or not isinstance(value, list):
            continue
        kept[str(key)] = [str(item) for item in value]
    return kept


def _calibration(raw: object) -> list[CalibrationIn]:
    profile = raw if isinstance(raw, dict) else {}
    items = profile.get("calibration")
    if not isinstance(items, list):
        return []
    kept: list[CalibrationIn] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        expected = item.get("expected")
        if not isinstance(expected, dict):
            continue
        kept.append(
            CalibrationIn(
                item=str(item.get("item", "")),
                expected={str(key): float(value) for key, value in expected.items()},
            )
        )
    return kept


def _hints(raw: object) -> list[str]:
    profile = raw if isinstance(raw, dict) else {}
    hints = profile.get("probe_hints")
    if not isinstance(hints, list):
        return []
    return [str(hint) for hint in hints]


def _sources(raw: object) -> list[SourceIn]:
    if not isinstance(raw, list):
        return []
    kept: list[SourceIn] = []
    for source in raw:
        if isinstance(source, dict) and source.get("title") and source.get("url"):
            kept.append(SourceIn(title=str(source["title"]), url=str(source["url"])))
    return kept


def _public(db: Session, row: Artifact) -> AdminArtifact:
    clues = row.clue_ladder if isinstance(row.clue_ladder, list) else []
    aliases = row.aliases if isinstance(row.aliases, list) else []
    status: Literal["draft", "published"] = "published" if row.status == "published" else "draft"
    publication = db.get(CorpusPublication, row.id)
    return AdminArtifact(
        pedagogy=guide_for(row),
        reading_text=row.reveal.get("reading_text", ""),
        indexed_revision=publication.revision_id if publication else None,
        id=row.id,
        name_en=row.name_en,
        name_zh_hant=row.name_zh_hant,
        aliases=[str(alias) for alias in aliases],
        theme=row.theme,
        difficulty="easy" if row.difficulty == "easy" else "hard",
        profile=_lists(row.profile),
        clue_ladder=[str(clue) for clue in clues],
        calibration=_calibration(row.profile),
        probe_hints=_hints(row.profile),
        summary=_summary(row.reveal),
        sources=_sources(row.sources),
        status=status,
        has_image=has_artifact_image(get_blob_store(), row.id),
        image_prompt=row.image_prompt,
    )


def _require(db: Session, artifact_id: str) -> Artifact:
    if safe_artifact_id(artifact_id) is None:
        raise APIError(404, "VALIDATION_ERROR", "That artifact was not found")
    row = db.get(Artifact, artifact_id)
    if row is None:
        raise APIError(404, "VALIDATION_ERROR", "That artifact was not found")
    return row


def _theme(value: str | None) -> str | None:
    if value is None:
        return None
    if value not in THEMES:
        raise APIError(422, "VALIDATION_ERROR", "Choose a known learning track")
    return value


def _slug(db: Session, name: str) -> str:
    raw = "".join(char.lower() if char.isalnum() else "-" for char in name)
    parts = [part for part in raw.split("-") if part]
    base = "-".join(parts)[:48] or "artifact"
    candidate = base
    number = 2
    while db.get(Artifact, candidate) is not None:
        candidate = f"{base}-{number}"
        number += 1
    return candidate


def _store_profile(
    lists: dict[str, list[str]],
    calibration: list[CalibrationIn],
    hints: list[str],
) -> dict[str, object]:
    stored: dict[str, object] = {key: value for key, value in lists.items()}
    stored["calibration"] = [item.model_dump() for item in calibration]
    stored["probe_hints"] = hints
    return stored


def _call(
    *,
    agent: str,
    provider: str,
    model_id: str,
    prompt: str,
    temperature: float,
    latency_ms: int,
    input_tokens: int,
    output_tokens: int,
    est_cost_usd: float,
) -> AICall:
    return AICall(
        id=uuid7(),
        turn_id=None,
        agent=agent,
        provider=provider,
        model_id=model_id,
        prompt_version=prompt,
        temperature=temperature,
        latency_ms=latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        est_cost_usd=est_cost_usd,
        outcome="ok",
        created_at=_now(),
    )


def _save_image(data: bytes, artifact_id: str, finder: FaceFinder) -> None:
    settings = get_settings()
    image = open_image(
        data,
        max_bytes=settings.max_upload_bytes,
        max_long_side=settings.max_long_side,
        max_pixels=settings.max_megapixels * 1_000_000,
    )
    reject_faces(image, finder, threshold=settings.face_score_threshold)
    jpeg = reencode_jpeg(image, quality=settings.jpeg_quality)
    save_artifact_image(get_blob_store(), artifact_id, jpeg)


_SAFE_CLUES = (
    "People meet me while they are out.",
    "My colour is easier to see than my name.",
    "I have one job, and I do it again and again.",
    "Look at the shape before you decide.",
    "A street or a home would notice if I were gone.",
)


def _names_leak(clue: str, name: str, chinese: str, aliases: list[str]) -> bool:
    haystack = folded(clue)
    needles = [name, chinese, *aliases]
    return any(len(folded(needle)) >= 4 and folded(needle) in haystack for needle in needles)


def _clues_without_names(
    clues: list[str],
    name: str,
    chinese: str,
    aliases: list[str],
) -> list[str]:
    cleaned: list[str] = []
    for index, clue in enumerate(clues):
        if not _names_leak(str(clue), name, chinese, aliases):
            cleaned.append(str(clue))
            continue
        replacement = _SAFE_CLUES[index % len(_SAFE_CLUES)]
        if _names_leak(replacement, name, chinese, aliases):
            replacement = "Look at how it is used."
        cleaned.append(replacement)
    return cleaned


def _assert_publishable(row: Artifact, *, check_image: bool) -> None:
    if check_image and not has_artifact_image(get_blob_store(), row.id):
        raise APIError(422, "VALIDATION_ERROR", "Add an image before publishing")
    clues = row.clue_ladder if isinstance(row.clue_ladder, list) else []
    if not clues or not str(clues[0]).strip():
        raise APIError(422, "VALIDATION_ERROR", "Add an opening riddle before publishing")
    aliases = [str(alias) for alias in row.aliases] if isinstance(row.aliases, list) else []
    for clue in clues:
        if _names_leak(str(clue), row.name_en, row.name_zh_hant, aliases):
            raise APIError(422, "VALIDATION_ERROR", "A clue names the artifact")
    words = len(_summary(row.reveal).split())
    if words < 60 or words > 100:
        raise APIError(422, "VALIDATION_ERROR", "The summary must be 60 to 100 words")
    if len(_calibration(row.profile)) < 3:
        raise APIError(422, "VALIDATION_ERROR", "Add at least three calibration items")


def _finder(request: Request) -> FaceFinder:
    finder = getattr(request.app.state, "face_finder", None)
    if not isinstance(finder, FaceFinder):
        return EmptyFinder()
    return finder


class ImageSearch(BaseModel):
    track: str = Field(min_length=1, max_length=40)
    query: str = Field(min_length=1, max_length=400)


class ImageMatch(BaseModel):
    artifact_id: str
    name: str
    image_url: str


@router.post("/v1/admin/corpus/images/search", response_model=list[ImageMatch])
def search_images(
    body: ImageSearch,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ImageMatch]:
    """Preview matching published reveal images for an educator's description."""
    rows = curated.published(db, body.track)
    if not rows:
        return []
    settings = get_settings()
    ensure_budget(db, settings)
    find = curated.retriever(settings, rows, images=True)
    choices = {
        point_id(r.id, "image"): ImageMatch(
            artifact_id=r.artifact_id,
            name=r.document["name_en"],
            image_url=f"/v1/artifacts/{r.id}/image",
        )
        for r in rows
    }
    db.rollback()
    calls: list[AICall] = []
    try:
        ids = find(body.query, calls, None)
    except Exception as exc:
        raise APIError(
            503, "AI_UNAVAILABLE", "Image search is unavailable", retryable=True
        ) from exc
    finally:
        db.add_all(calls)
        db.commit()
    return [choices[key] for key in ids if key in choices]


@router.get("/v1/admin/artifacts", response_model=list[AdminArtifact])
def list_artifacts(
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AdminArtifact]:
    """List every artifact draft and published card. Admins only."""
    del user
    rows = list(db.scalars(select(Artifact).order_by(Artifact.name_en)))
    return [_public(db, row) for row in rows]


@router.get("/v1/admin/artifacts/{artifact_id}", response_model=AdminArtifact)
def read_artifact(
    artifact_id: str,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminArtifact:
    """Read one artifact draft. Admins only."""
    del user
    return _public(db, _require(db, artifact_id))


@router.post("/v1/admin/artifacts", response_model=AdminArtifact, status_code=201)
async def create_artifact(
    body: ArtifactCreate,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminArtifact:
    """Draft an artifact from criteria. Admins only."""
    settings = get_settings()
    chosen = _theme(body.theme)
    admin_id = user.id
    ensure_budget(db, settings)
    db.rollback()
    started = time.perf_counter()
    result = await draft_artifact(
        llm_for(settings, "author"),
        criteria=body.criteria,
        theme=chosen,
        temperature=settings.temperatures["author"],
        timeout_s=settings.text_timeout_s,
    )
    draft = result.value
    if not isinstance(draft, ArtifactDraft):
        raise APIError(502, "AI_UNAVAILABLE", "The author could not draft an artifact")
    if chosen is not None:
        draft.theme = chosen
    elif draft.theme not in THEMES:
        draft.theme = "street-life"
    artifact_id = _slug(db, draft.name.en)
    accessed = _now().date().isoformat()
    row = Artifact(
        id=artifact_id,
        name_en=draft.name.en,
        name_zh_hant=draft.name.zh_hant,
        aliases=draft.aliases,
        theme=draft.theme,
        difficulty=body.difficulty,
        profile=_store_profile(
            draft.profile,
            [CalibrationIn(item=item.item, expected=item.expected) for item in draft.calibration],
            draft.probe_hints,
        ),
        clue_ladder=[draft.opening_riddle],
        reveal={
            "pedagogy": draft.pedagogy.model_dump(),
            "summary": draft.summary,
            "image": f"blobs/artifacts/{artifact_id}.jpg",
            "licence": "Admin-supplied picture of the object.",
        },
        sources=[
            {"title": source.title, "url": str(source.url), "accessed": accessed}
            for source in body.sources
        ],
        corpus_version="admin",
        status="draft",
        created_by=admin_id,
        created_at=_now(),
        image_prompt=draft.image_prompt,
    )
    db.add(row)
    db.add(
        _call(
            agent="author",
            provider=settings.provider("author"),
            model_id=result.model_id,
            prompt=settings.prompts["author"],
            temperature=settings.temperatures["author"],
            latency_ms=max(result.latency_ms, int((time.perf_counter() - started) * 1000)),
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            est_cost_usd=result.est_cost_usd,
        )
    )
    db.commit()
    db.refresh(row)
    return _public(db, row)


@router.patch("/v1/admin/artifacts/{artifact_id}", response_model=AdminArtifact)
def patch_artifact(
    artifact_id: str,
    body: ArtifactPatch,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminArtifact:
    """Edit an artifact draft. Admins only."""
    del user
    row = _require(db, artifact_id)
    if body.theme is not None:
        row.theme = _theme(body.theme) or row.theme
    if body.difficulty is not None:
        row.difficulty = body.difficulty
    if body.name_en is not None:
        row.name_en = body.name_en
    if body.name_zh_hant is not None:
        row.name_zh_hant = body.name_zh_hant
    if body.aliases is not None:
        row.aliases = body.aliases
    if body.clue_ladder is not None:
        row.clue_ladder = body.clue_ladder
    if body.reading_text is not None:
        row.reveal = dict(row.reveal) | {"reading_text": body.reading_text.strip()}
    if body.pedagogy is not None:
        row.reveal = dict(row.reveal) | {"pedagogy": body.pedagogy.model_dump()}
    if body.summary is not None:
        reveal = dict(row.reveal) if isinstance(row.reveal, dict) else {}
        reveal["summary"] = body.summary
        row.reveal = reveal
    if body.sources is not None:
        accessed = _now().date().isoformat()
        row.sources = [
            {"title": source.title, "url": str(source.url), "accessed": accessed}
            for source in body.sources
        ]
    if body.image_prompt is not None:
        row.image_prompt = body.image_prompt
    if body.profile is not None or body.calibration is not None or body.probe_hints is not None:
        lists = body.profile if body.profile is not None else _lists(row.profile)
        if body.calibration is not None:
            calibration = body.calibration
        else:
            calibration = _calibration(row.profile)
        hints = body.probe_hints if body.probe_hints is not None else _hints(row.profile)
        row.profile = _store_profile(lists, calibration, hints)
    db.commit()
    db.refresh(row)
    return _public(db, row)


@router.put("/v1/admin/artifacts/{artifact_id}/image", response_model=AdminArtifact)
async def upload_image(
    artifact_id: str,
    request: Request,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    image: Annotated[UploadFile, File()],
) -> AdminArtifact:
    """Attach an uploaded picture to an artifact. Admins only."""
    del user
    row = _require(db, artifact_id)
    target = row.id
    db.rollback()
    data = await image.read()
    _save_image(data, target, _finder(request))
    return _public(db, _require(db, target))


@router.post("/v1/admin/artifacts/{artifact_id}/image/link", response_model=AdminArtifact)
async def link_image(
    artifact_id: str,
    body: ImageLink,
    request: Request,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminArtifact:
    """Attach a picture from a public HTTPS link. Admins only."""
    del user
    settings = get_settings()
    row = _require(db, artifact_id)
    target = row.id
    db.rollback()
    data = await fetch_public_image(
        body.url,
        max_bytes=settings.max_upload_bytes,
        timeout_s=settings.text_timeout_s,
    )
    _save_image(data, target, _finder(request))
    return _public(db, _require(db, target))


@router.post("/v1/admin/artifacts/{artifact_id}/publish", response_model=AdminArtifact)
def publish_artifact(
    artifact_id: str,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminArtifact:
    """Publish a hidden artifact for use in learning sessions. Admins only."""
    del user
    row = _require(db, artifact_id)
    aliases = [str(alias) for alias in row.aliases] if isinstance(row.aliases, list) else []
    clues = [str(clue) for clue in row.clue_ladder] if isinstance(row.clue_ladder, list) else []
    row.clue_ladder = _clues_without_names(clues, row.name_en, row.name_zh_hant, aliases)
    curated_target = (
        row.theme == "history"
        or bool(row.reveal.get("reading_text"))
        or db.get(CorpusPublication, row.id) is not None
    )
    _assert_publishable(row, check_image=not curated_target)
    others = [
        curated.target(r) for r in curated.published(db, row.theme) if r.artifact_id != row.id
    ]
    rules = DisclosureRules.for_track([row, *others])
    rules.validate_guide(guide_for(row), row.clue_ladder[0])
    if curated_target:
        # Save any repaired clues before external indexing.
        db.commit()
        curated.publish(db, row, get_settings())
        return _public(db, row)
    row.status = "published"
    db.commit()
    db.refresh(row)
    return _public(db, row)


@router.delete("/v1/admin/artifacts/{artifact_id}", status_code=204)
def delete_artifact(
    artifact_id: str,
    user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Delete an artifact that is not in play. Admins only."""
    del user
    row = _require(db, artifact_id)
    in_play = db.scalar(select(SessionRow.id).where(SessionRow.artifact_id == row.id))
    scored = db.scalar(select(ItemScore.id).where(ItemScore.artifact_id == row.id))
    indexed = db.scalar(
        select(CorpusRevision.id).where(CorpusRevision.artifact_id == artifact_id).limit(1)
    )
    if in_play is not None or scored is not None or indexed is not None:
        raise APIError(
            409,
            "VALIDATION_ERROR",
            "That artifact is in use",
            detail="End the sessions that use it before deleting it.",
        )
    db.execute(delete(ScoreCache).where(ScoreCache.artifact_id == row.id))
    db.delete(row)
    db.commit()
    delete_artifact_image(get_blob_store(), artifact_id)
