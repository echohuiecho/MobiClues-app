from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.learning_rounds import KnowledgeLevel, LearningProgress, Phase
from app.db.base import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name="ck_users_role"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    device_id: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(80))
    friend_code: Mapped[str] = mapped_column(String(6), unique=True)
    role: Mapped[str] = mapped_column(String(16), default="user")
    password_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)
    consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'published')", name="ck_artifacts_status"),
    )

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name_en: Mapped[str] = mapped_column(String(120))
    name_zh_hant: Mapped[str] = mapped_column(String(120))
    aliases: Mapped[Any] = mapped_column(JSON)
    theme: Mapped[str] = mapped_column(String(40))
    difficulty: Mapped[str] = mapped_column(String(8), default="hard", server_default="hard")
    profile: Mapped[Any] = mapped_column(JSON)
    clue_ladder: Mapped[Any] = mapped_column(JSON)
    reveal: Mapped[Any] = mapped_column(JSON)
    sources: Mapped[Any] = mapped_column(JSON)
    corpus_version: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="published")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    image_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)


class CorpusRevision(Base):
    """Immutable citable passages, scoring profile and image reference."""

    __tablename__ = "corpus_revisions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"))
    track: Mapped[str] = mapped_column(String(40))
    document: Mapped[dict[str, Any]] = mapped_column(JSON)
    embeddings: Mapped[dict[str, Any]] = mapped_column(JSON)


class CorpusPublication(Base):
    __tablename__ = "corpus_publications"
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), primary_key=True)
    revision_id: Mapped[str] = mapped_column(ForeignKey("corpus_revisions.id"))

    __mapper_args__ = {"version_id_col": revision_id, "version_id_generator": False}


class TrackAssignment(Base):
    """A fixed target for new sessions. An absent row means automatic assignment."""

    __tablename__ = "track_assignments"
    track: Mapped[str] = mapped_column(String(40), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(
        ForeignKey("corpus_publications.artifact_id", ondelete="CASCADE")
    )


class SessionCorpus(Base):
    __tablename__ = "session_corpora"
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id"), primary_key=True)
    target_revision: Mapped[str] = mapped_column(ForeignKey("corpus_revisions.id"))
    track_revisions: Mapped[list[str]] = mapped_column(JSON)


class Participant(Base):
    """Private mapping created when a verified account enters the learning workflow."""

    __tablename__ = "participants"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    participant_id: Mapped[str] = mapped_column(
        String(36), unique=True, default=lambda: str(uuid4())
    )


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'won', 'ended')", name="ck_sessions_status"),
        Index(
            "uq_sessions_active_owner",
            "user_id",
            unique=True,
            sqlite_where=text("status = 'active' AND NOT multiple_sessions"),
            postgresql_where=text("status = 'active' AND NOT multiple_sessions"),
        ),
        Index("uq_sessions_learner_assignment", "user_id", "assignment_no", unique=True),
        Index("uq_sessions_workflow_owner", "id", "user_id", "workflow_version", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    workflow_version: Mapped[str] = mapped_column(
        String(16),
        CheckConstraint(
            "workflow_version = 'legacy' OR "
            "(workflow_version = 'learning_v1' AND max_rounds = 3 AND round_no BETWEEN 1 AND 3)",
            name="ck_sessions_workflow",
        ),
        default="legacy",
        server_default="legacy",
    )
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"))
    status: Mapped[str] = mapped_column(String(16))
    round_no: Mapped[int] = mapped_column(Integer)
    max_rounds: Mapped[int] = mapped_column(Integer)
    clue_level: Mapped[int] = mapped_column(Integer)
    best_aggregate: Mapped[float | None] = mapped_column(Float)
    version: Mapped[int] = mapped_column(Integer)
    theme: Mapped[str | None] = mapped_column(String(40))
    fusion_round: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    title: Mapped[str | None] = mapped_column(String(80))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assignment_no: Mapped[int | None] = mapped_column(Integer)
    multiple_sessions: Mapped[bool] = mapped_column(default=False, server_default=text("false"))

    # Every UPDATE carries "AND version = <old>"; the code still sets the new version itself.
    # Two turns racing on one session: the second gets a conflict instead of overwriting.
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}


class Turn(Base):
    __tablename__ = "turns"
    __table_args__ = (
        Index("uq_turns_session_id_id", "session_id", "id", unique=True),
        UniqueConstraint("user_id", "idempotency_key", name="uq_turns_idempotency"),
        CheckConstraint(
            "kind IN ('capture', 'fusion', 'evaluate', 'guess', 'chat')",
            name="ck_turns_kind",
        ),
        CheckConstraint(
            "status IN ('pending', 'completed', 'failed', 'rejected')",
            name="ck_turns_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    request_hash: Mapped[str] = mapped_column(String(64))
    response_json: Mapped[Any | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(40))
    timings_ms: Mapped[Any | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Item(Base):
    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint(
            "origin IN ('capture', 'fusion', 'trade', 'starter')",
            name="ck_items_origin",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    origin: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    markings: Mapped[Any] = mapped_column(JSON)
    materials: Mapped[Any] = mapped_column(JSON)
    visual_features: Mapped[Any] = mapped_column(JSON)
    image_sha256: Mapped[str | None] = mapped_column(String(64))
    parent_a_id: Mapped[str | None] = mapped_column(ForeignKey("items.id"))
    parent_b_id: Mapped[str | None] = mapped_column(ForeignKey("items.id"))
    created_turn_id: Mapped[str | None] = mapped_column(ForeignKey("turns.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ItemScore(Base):
    __tablename__ = "item_scores"
    __table_args__ = (
        Index("uq_item_score_discovery", "session_id", "item_id", "turn_id", "id", unique=True),
        CheckConstraint("conceptual >= 0 AND conceptual <= 10", name="ck_score_conceptual"),
        CheckConstraint("cultural >= 0 AND cultural <= 10", name="ck_score_cultural"),
        CheckConstraint("visual >= 0 AND visual <= 10", name="ck_score_visual"),
        CheckConstraint("aggregate >= 0 AND aggregate <= 10", name="ck_score_aggregate"),
        CheckConstraint("tier IN ('U', 'N', 'R', 'SR', 'SSR', 'UR')", name="ck_score_tier"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"))
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"))
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id"))
    conceptual: Mapped[float] = mapped_column(Float)
    cultural: Mapped[float] = mapped_column(Float)
    visual: Mapped[float] = mapped_column(Float)
    aggregate: Mapped[float] = mapped_column(Float)
    tier: Mapped[str] = mapped_column(String(4))
    evidence: Mapped[Any] = mapped_column(JSON)
    samples: Mapped[Any] = mapped_column(JSON)
    prompt_version: Mapped[str] = mapped_column(String(16))
    model_id: Mapped[str] = mapped_column(String(120))
    turn_id: Mapped[str] = mapped_column(ForeignKey("turns.id"))
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LearningAction(Base):
    __tablename__ = "learning_actions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "round_no"], ["session_rounds.session_id", "session_rounds.round_no"]
        ),
        ForeignKeyConstraint(["session_id", "turn_id"], ["turns.session_id", "turns.id"]),
        CheckConstraint(
            "action IN ('opening','probe_answer','question','item_discussion','debrief',"
            "'close_round','capture','fusion','final_submission')",
            name="ck_learning_action",
        ),
    )
    turn_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36))
    round_no: Mapped[int]
    action: Mapped[str] = mapped_column(String(20))


class Assessment(Base):
    __tablename__ = "learner_assessments"
    __table_args__ = (
        CheckConstraint(
            "level IN ('NO_KNOWLEDGE','SOME_KNOWLEDGE','KNOWLEDGEABLE')", name="ck_assessment_level"
        ),
    )
    turn_id: Mapped[str] = mapped_column(ForeignKey("learning_actions.turn_id"), primary_key=True)
    level: Mapped[str] = mapped_column(String(20))
    rationale: Mapped[str] = mapped_column(Text)
    misconceptions: Mapped[list[str]] = mapped_column(JSON)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON)


class AgentDecision(Base):
    __tablename__ = "agent_decisions"
    __table_args__ = (UniqueConstraint("turn_id", "node", name="uq_decision_turn_node"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    turn_id: Mapped[str] = mapped_column(ForeignKey("learning_actions.turn_id"))
    node: Mapped[str] = mapped_column(String(24))
    prompt_version: Mapped[str] = mapped_column(String(16))
    output: Mapped[dict[str, Any]] = mapped_column(JSON)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON)
    ai_call_id: Mapped[str | None] = mapped_column(ForeignKey("ai_calls.id"), unique=True)


class Message(Base):
    __tablename__ = "messages"
    entry_type: Mapped[str | None] = mapped_column(String(24))
    peer_number: Mapped[int | None]
    __table_args__ = (
        CheckConstraint("role IN ('user', 'agent', 'system')", name="ck_messages_role"),
        CheckConstraint(
            "agent IS NULL OR agent IN "
            "('curator', 'alchemist', 'assessor', 'tutor', 'referee', 'merchant', 'guardian')",
            name="ck_messages_agent",
        ),
        Index("ix_messages_session_created", "session_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id"), nullable=True)
    turn_id: Mapped[str | None] = mapped_column(ForeignKey("turns.id"))
    role: Mapped[str] = mapped_column(String(16))
    agent: Mapped[str | None] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    attachment_item_id: Mapped[str | None] = mapped_column(ForeignKey("items.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Clue(Base):
    __tablename__ = "clues"
    __table_args__ = (
        Index("uq_clues_session_id_id", "session_id", "id", unique=True),
        Index("uq_clue_discovery", "session_id", "turn_id", "id", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id"))
    turn_id: Mapped[str] = mapped_column(ForeignKey("turns.id"))
    level: Mapped[int] = mapped_column(Integer)
    dimension: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    leak_check_passed: Mapped[bool] = mapped_column()


class SessionRound(Base):
    """The row selected by sessions.round_no is the current learning snapshot."""

    __tablename__ = "session_rounds"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "user_id", "workflow_version"],
            ["sessions.id", "sessions.user_id", "sessions.workflow_version"],
        ),
        ForeignKeyConstraint(
            ["session_id", "assessment_turn_id"], ["turns.session_id", "turns.id"]
        ),
        ForeignKeyConstraint(["session_id", "latest_clue_id"], ["clues.session_id", "clues.id"]),
        CheckConstraint("workflow_version = 'learning_v1'", name="ck_rounds_workflow"),
        CheckConstraint("round_no BETWEEN 1 AND 3", name="ck_rounds_number"),
        CheckConstraint("photos BETWEEN 0 AND 5", name="ck_rounds_photos"),
        CheckConstraint("fusions BETWEEN 0 AND 1", name="ck_rounds_fusions"),
        CheckConstraint("questions BETWEEN 0 AND 3", name="ck_rounds_questions"),
        CheckConstraint("turn_sequence >= 0", name="ck_rounds_sequence"),
        CheckConstraint(
            "(phase = 'opening_probes' AND round_no = 1) OR phase = 'discovery' OR "
            "(phase IN ('final_submission', 'revealed') AND round_no = 3)",
            name="ck_rounds_phase",
        ),
        CheckConstraint(
            "(phase = 'opening_probes' AND level IS NULL) OR "
            "(phase <> 'opening_probes' AND level IS NOT NULL AND "
            "level IN ('NO_KNOWLEDGE', 'SOME_KNOWLEDGE', 'KNOWLEDGEABLE'))",
            name="ck_rounds_level",
        ),
    )

    session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    round_no: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("participants.user_id"))
    workflow_version: Mapped[str] = mapped_column(String(16), default="learning_v1")
    phase: Mapped[Phase] = mapped_column(String(16))
    level: Mapped[KnowledgeLevel | None] = mapped_column(String(16))
    photos: Mapped[int] = mapped_column(default=0)
    fusions: Mapped[int] = mapped_column(default=0)
    questions: Mapped[int] = mapped_column(default=0)
    debriefed: Mapped[bool] = mapped_column(default=False)
    turn_sequence: Mapped[int] = mapped_column(default=0)
    assessment_turn_id: Mapped[str | None] = mapped_column(String(36))
    latest_clue_id: Mapped[str | None] = mapped_column(String(36))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def progress(self) -> LearningProgress:
        return LearningProgress(
            round_no=self.round_no,
            phase=self.phase,
            level=self.level,
            photos=self.photos,
            fusions=self.fusions,
            questions=self.questions,
            debriefed=self.debriefed,
        )


class Discovery(Base):
    __tablename__ = "session_discoveries"
    __table_args__ = (
        UniqueConstraint("session_id", "item_id", name="uq_discovery_session_item"),
        CheckConstraint(
            "(parent_a_id IS NULL AND parent_b_id IS NULL) OR "
            "(parent_a_id IS NOT NULL AND parent_b_id IS NOT NULL AND parent_a_id <> parent_b_id "
            "AND item_id <> parent_a_id AND item_id <> parent_b_id)",
            name="ck_discovery_parents",
        ),
        ForeignKeyConstraint(
            ["session_id", "round_no"], ["session_rounds.session_id", "session_rounds.round_no"]
        ),
        ForeignKeyConstraint(
            ["session_id", "item_id", "turn_id", "score_id"],
            [
                "item_scores.session_id",
                "item_scores.item_id",
                "item_scores.turn_id",
                "item_scores.id",
            ],
        ),
        ForeignKeyConstraint(
            ["session_id", "turn_id", "clue_id"], ["clues.session_id", "clues.turn_id", "clues.id"]
        ),
        ForeignKeyConstraint(
            ["session_id", "parent_a_id"],
            ["session_discoveries.session_id", "session_discoveries.item_id"],
        ),
        ForeignKeyConstraint(
            ["session_id", "parent_b_id"],
            ["session_discoveries.session_id", "session_discoveries.item_id"],
        ),
    )

    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36))
    round_no: Mapped[int]
    turn_id: Mapped[str] = mapped_column(String(36), unique=True)
    score_id: Mapped[str] = mapped_column(String(36))
    clue_id: Mapped[str] = mapped_column(String(36))
    parent_a_id: Mapped[str | None] = mapped_column(String(36))
    parent_b_id: Mapped[str | None] = mapped_column(String(36))
    attributes: Mapped[dict[str, str]] = mapped_column(JSON)
    lineage: Mapped[dict[str, str] | None] = mapped_column(JSON(none_as_null=True))
    learner_note: Mapped[str | None] = mapped_column(Text)
    policy_version: Mapped[str] = mapped_column(String(32))
    profile_version: Mapped[str] = mapped_column(String(64))


class FinalSubmission(Base):
    __tablename__ = "final_submissions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "item_id"],
            ["session_discoveries.session_id", "session_discoveries.item_id"],
        ),
        ForeignKeyConstraint(["session_id", "turn_id"], ["turns.session_id", "turns.id"]),
    )

    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id"), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(36))
    turn_id: Mapped[str] = mapped_column(String(36), unique=True)


class Guess(Base):
    __tablename__ = "guesses"
    __table_args__ = (
        CheckConstraint("method IN ('alias', 'fuzzy', 'llm')", name="ck_guesses_method"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id"))
    turn_id: Mapped[str] = mapped_column(ForeignKey("turns.id"))
    text: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    correct: Mapped[bool] = mapped_column()
    method: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Float)


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (Index("uq_event_session_sequence", "session_id", "sequence_no", unique=True),)
    sequence_no: Mapped[int | None]

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    turn_id: Mapped[str | None] = mapped_column(ForeignKey("turns.id"))
    type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[Any] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InventorySnapshot(Base):
    __tablename__ = "inventory_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id"))
    turn_id: Mapped[str] = mapped_column(ForeignKey("turns.id"), unique=True)
    item_ids: Mapped[Any] = mapped_column(JSON)


class Trade(Base):
    __tablename__ = "trades"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'accepted', 'declined', 'cancelled')",
            name="ck_trades_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    from_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    to_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    offered_item_id: Mapped[str] = mapped_column(ForeignKey("items.id"))
    requested_item_id: Mapped[str | None] = mapped_column(ForeignKey("items.id"))
    status: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Accepting, declining, or cancelling the same offer twice: only the first one wins.
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}


class AICall(Base):
    __tablename__ = "ai_calls"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('ok', 'schema_error', 'timeout', 'refused')",
            name="ck_ai_calls_outcome",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    turn_id: Mapped[str | None] = mapped_column(ForeignKey("turns.id"))
    agent: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(16))
    model_id: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(16))
    temperature: Mapped[float] = mapped_column(Float)
    latency_ms: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    est_cost_usd: Mapped[float] = mapped_column(Float)
    outcome: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SafetyRejection(Base):
    __tablename__ = "safety_rejections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    image_sha256: Mapped[str] = mapped_column(String(64))
    reason_code: Mapped[str] = mapped_column(String(40))
    detector: Mapped[str] = mapped_column(String(40))
    detail: Mapped[Any] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ScoreCache(Base):
    __tablename__ = "score_cache"

    image_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), primary_key=True)
    prompt_version: Mapped[str] = mapped_column(String(16), primary_key=True)
    model_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    result_json: Mapped[Any] = mapped_column(JSON)
