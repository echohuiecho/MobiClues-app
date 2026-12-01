from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, PlainSerializer, StringConstraints

TierName = Literal["U", "N", "R", "SR", "SSR", "UR"]
ItemOrigin = Literal["capture", "fusion", "trade", "starter"]
SessionStatus = Literal["active", "won", "ended"]
Difficulty = Literal["easy", "hard"]
AgentName = Literal[
    "curator",
    "alchemist",
    "assessor",
    "tutor",
    "referee",
    "merchant",
    "guardian",
]


def _utc_z(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


UtcDateTime = Annotated[datetime, PlainSerializer(_utc_z, when_used="json")]


class UploadLimits(BaseModel):
    max_bytes: int
    max_long_side: int


class HealthStatus(BaseModel):
    status: str
    database: str
    providers: str


class ServerMeta(BaseModel):
    api_version: str
    providers: dict[str, str]
    models: dict[str, str]
    prompt_versions: dict[str, str]
    upload_limits: UploadLimits


class User(BaseModel):
    id: str
    device_id: str
    display_name: str
    friend_code: str
    role: Literal["user", "admin"] = "user"
    consented_at: UtcDateTime | None = None
    created_at: UtcDateTime


class AuthRequest(BaseModel):
    device_id: str
    display_name: str


class LoginRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class PlayerCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    # Supabase Auth's default minimum is 6 characters.
    password: str = Field(min_length=6, max_length=128)


class AuthResponse(BaseModel):
    token: str
    user: User


class Score(BaseModel):
    conceptual: float
    cultural: float
    visual: float
    aggregate: float
    tier: TierName


class ScorePart(BaseModel):
    label: str
    counted: bool
    score: Score


def score_parts_from(evidence: object) -> list[ScorePart]:
    if not isinstance(evidence, dict):
        return []
    rows = evidence.get("parts")
    if not isinstance(rows, list):
        return []
    parts: list[ScorePart] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = row.get("label")
        tier = row.get("tier")
        if not isinstance(label, str) or not label.strip():
            continue
        if tier not in {"U", "N", "R", "SR", "SSR", "UR"}:
            continue
        try:
            conceptual = float(row["conceptual"])
            cultural = float(row["cultural"])
            visual = float(row["visual"])
            aggregate = float(row["aggregate"])
        except (KeyError, TypeError, ValueError):
            continue
        parts.append(
            ScorePart(
                label=label[:60],
                counted=bool(row.get("counted")),
                score=Score(
                    conceptual=conceptual,
                    cultural=cultural,
                    visual=visual,
                    aggregate=aggregate,
                    tier=tier,
                ),
            )
        )
    return parts


class Item(BaseModel):
    id: str
    title: str
    origin: ItemOrigin
    description: str
    markings: list[str]
    materials: list[str]
    image_url: str
    parents: list[str] | None = None
    score: Score | None = None
    score_parts: list[ScorePart] = Field(default_factory=list)
    discovery: DiscoveryContext | None = None


class DiscoveryContext(BaseModel):
    session_id: str
    round_no: int
    learner_note: str | None
    attributes: dict[str, str]
    lineage: dict[str, str] | None
    clue: str


class ItemPage(BaseModel):
    items: list[Item]
    next_cursor: str | None = None


class HistoricalScore(Score):
    session_id: str
    scored_at: UtcDateTime


class ItemDetail(Item):
    scores: list[HistoricalScore]
    parent_items: list[Item]


class LearningState(BaseModel):
    planned_pair_ids: tuple[str, str] | None = None
    phase: Literal["opening_probes", "discovery", "final_submission", "revealed"]
    photos: int
    fusions: int
    questions: int
    debriefed: bool
    can_close: bool


class SessionRename(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class SessionSummary(BaseModel):
    id: str
    title: str | None
    started_at: datetime
    theme: str | None
    status: SessionStatus
    round_no: int
    max_rounds: int
    version: int


class Session(BaseModel):
    title: str | None = None
    started_at: datetime | None = None
    learning: LearningState | None = None
    id: str
    status: SessionStatus
    round_no: int
    max_rounds: int
    clue_level: int
    best_aggregate: float | None = None
    version: int
    theme: str | None = Field(default=None, title="Learning track")
    current_clue: Clue | None = None
    difficulty: Difficulty | None = None


class Clue(BaseModel):
    level: int
    dimension: str
    text: str


class Attachment(BaseModel):
    type: str
    item_id: str


class Message(BaseModel):
    entry_type: str | None = None
    peer_number: int | None = None
    id: str
    role: Literal["user", "agent", "system"]
    text: str
    created_at: UtcDateTime
    agent: AgentName | None = None
    attachment: Attachment | None = None


class MessagePage(BaseModel):
    messages: list[Message]
    next: str | None = None


class MessageList(BaseModel):
    messages: list[Message]


class TurnResult(BaseModel):
    turn_id: str
    session: Session
    messages: list[Message]
    timings_ms: dict[str, int]
    item: Item | None = None
    clue: Clue | None = None


class Citation(BaseModel):
    title: str
    url: str


class ArtifactCard(BaseModel):
    name: str
    theme: str = Field(title="Learning track")
    summary: str
    image_url: str
    sources: list[Citation]
    difficulty: Difficulty | None = None


class Reveal(BaseModel):
    submitted_item_id: str | None = None
    reflection_prompt: str | None = None
    artifact: ArtifactCard
    rounds_used: int
    best_item: Item | None = None


class GuessResult(BaseModel):
    correct: bool
    messages: list[Message]
    session: Session
    reveal: Reveal | None = None


class Trade(BaseModel):
    id: str
    from_user_id: str
    to_user_id: str
    offered_item_id: str
    status: Literal["open", "accepted", "declined", "cancelled"]
    version: int
    created_at: UtcDateTime
    requested_item_id: str | None = None
    resolved_at: UtcDateTime | None = None
    offered_title: str | None = None
    requested_title: str | None = None


class TradeList(BaseModel):
    trades: list[Trade]


class TradableItem(BaseModel):
    id: str
    title: str


class TradableItemList(BaseModel):
    items: list[TradableItem]


class TradeOffer(BaseModel):
    to_friend_code: str
    offered_item_id: str
    requested_item_id: str | None = None


class ClientChecks(BaseModel):
    exif_stripped: bool
    faces_checked: bool
    faces_found: int
    pii_checked: bool
    client_version: str
    sanitize_ms: int


class Problem(BaseModel):
    type: str
    title: str
    status: int
    code: str
    retryable: bool
    detail: str | None = None
    request_id: str | None = None
    session_id: str | None = None


class ChatRequest(BaseModel):
    planned_pair_ids: tuple[str, str] | None = None
    action: (
        Literal["probe_answer", "question", "item_discussion", "debrief", "close_round"] | None
    ) = None
    peers: bool = False
    reflection: bool = False
    session_version: int | None = None
    text: str
    item_id: str | None = None


class FusionRequest(BaseModel):
    item_a_id: str
    item_b_id: str
    learner_note: str | None = Field(default=None, max_length=300)


class FinalSelection(BaseModel):
    item_id: str


class EvaluateRequest(BaseModel):
    item_id: str
    text: str | None = None


class GuessRequest(BaseModel):
    text: str
    reason: str | None = None


class SessionStart(BaseModel):
    multiple_sessions: bool = False
    workflow: Literal["learning_v1"] | None = None
    theme: str | None = Field(default=None, title="Learning track")
    difficulty: Difficulty | None = None
