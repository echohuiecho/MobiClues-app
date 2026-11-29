from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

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


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'won', 'ended')", name="ck_sessions_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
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

    # Every UPDATE carries "AND version = <old>"; the code still sets the new version itself.
    # Two turns racing on one expedition: the second gets a conflict instead of overwriting.
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}


class Turn(Base):
    __tablename__ = "turns"
    __table_args__ = (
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


class Message(Base):
    __tablename__ = "messages"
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

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id"))
    turn_id: Mapped[str] = mapped_column(ForeignKey("turns.id"))
    level: Mapped[int] = mapped_column(Integer)
    dimension: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    leak_check_passed: Mapped[bool] = mapped_column()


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
