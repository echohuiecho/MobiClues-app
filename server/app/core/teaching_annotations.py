"""Spoiler-safe labels for committed learning messages, in tutoring graph order."""

from collections import defaultdict

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentDecision, Assessment, ItemScore, LearningAction, Message

LEVEL = {
    "NO_KNOWLEDGE": "No knowledge",
    "SOME_KNOWLEDGE": "Some knowledge",
    "KNOWLEDGEABLE": "Knowledgeable",
}
MOVES = {
    "debrief_clue": "Clue debrief",
    "probing_question": "Probing question",
    "misconception_probe": "Checking a misconception",
    "analogy": "Everyday analogy",
    "explain": "Explanation",
    "critique_item": "Item critique",
    "encourage_next_action": "Planning the next action",
}
ROUTES = {
    "skip": "Retrieval skipped",
    "reuse": "Earlier evidence reused",
    "fresh": "Fresh retrieval",
}


class TeachingTag(BaseModel):
    role: str
    label: str
    values: list[str | int] = Field(default_factory=list)


def tag(role: str, label: str, *values: str | int) -> TeachingTag:
    return TeachingTag(role=role, label=label, values=list(values))


def reply_tags(nodes: dict[str, AgentDecision], attached: bool) -> list[TeachingTag]:
    tags = []
    if scaffold := nodes.get("scaffold"):
        move = next(
            (
                MOVES[m]
                for m in scaffold.output.get("moves", [])
                if isinstance(m, str) and m in MOVES
            ),
            "Guided support",
        )
        tags.append(tag("Scaffolding Agent", move))
    if gate := nodes.get("gate"):
        route = ROUTES.get(gate.output.get("route", ""))
        if route:
            tags.append(tag("Gating Agent", route))
    if "refine" in nodes:
        tags.append(tag("Query Refiner", "Query prepared"))
    if retrieved := nodes.get("retrieve"):
        count = len(retrieved.evidence_ids)
        if count > 1:
            tags.append(tag("Retriever", "{{0}} passages found", count))
        else:
            tags.append(tag("Retriever", "1 passage found" if count else "No passages found"))
    if "answer" in nodes:
        tags.append(
            tag("Answer Generator", "Attached item discussed" if attached else "Tutor reply")
        )
    return tags


def teaching_annotations(db: Session, session_id: str) -> dict[str, list[TeachingTag]]:
    turn_ids = select(LearningAction.turn_id).where(LearningAction.session_id == session_id)
    nodes: dict[str, dict[str, AgentDecision]] = defaultdict(dict)
    for decision in db.scalars(select(AgentDecision).where(AgentDecision.turn_id.in_(turn_ids))):
        nodes[decision.turn_id][decision.node] = decision
    levels = dict(
        db.execute(
            select(Assessment.turn_id, Assessment.level).where(Assessment.turn_id.in_(turn_ids))
        ).all()
    )
    scores = dict(
        db.execute(
            select(ItemScore.turn_id, ItemScore.tier).where(ItemScore.session_id == session_id)
        ).all()
    )
    rows = db.execute(
        select(Message, LearningAction.action)
        .join(LearningAction, Message.turn_id == LearningAction.turn_id)
        .where(Message.session_id == session_id, LearningAction.session_id == session_id)
        .order_by(Message.created_at, Message.id)
    )
    result: dict[str, list[TeachingTag]] = {}
    attached: set[str] = set()
    prior = None
    questions = []
    probe_no = 0
    probe_total = 0
    offset = 0
    for message, action in rows:
        turn = message.turn_id
        if not turn:
            continue
        if message.role == "user":
            if message.attachment_item_id:
                attached.add(turn)
            continue
        decisions = nodes.get(turn, {})
        entry = message.entry_type
        tags = []
        if entry == "probe":
            if opening := decisions.get("opening"):
                questions = opening.output.get("questions", [])
                probe_no = 0
                offset = opening.output.get("position", 1) - 1
                probe_total = opening.output.get("total", len(questions))
            if probe_no < len(questions):
                question = questions[probe_no]
                kind = question.get("level") if isinstance(question, dict) else None
                label = {
                    "recall": "Recall probe",
                    "conceptual": "Conceptual probe",
                    "applied": "Applied probe",
                }.get(str(kind), "Opening probe")
                tags.append(
                    tag(
                        "Knowledge Checker",
                        "{{0}} {{1}} of {{2}}",
                        label,
                        offset + probe_no + 1,
                        probe_total,
                    )
                )
            probe_no += 1
        elif entry in {"answer", "debrief", "round_closed"}:
            if current := LEVEL.get(levels.get(turn, "")):
                if prior and current == prior:
                    tags.append(tag("Knowledge Checker", "{{0}} retained", current))
                elif prior:
                    tags.append(tag("Knowledge Checker", "{{0}} → {{1}}", prior, current))
                else:
                    tags.append(tag("Knowledge Checker", current))
                prior = current
            tags.extend(reply_tags(decisions, turn in attached))
        elif entry == "clue" and action in {"capture", "fusion"} and turn in scores:
            tags.append(
                tag("Item creation" if action == "capture" else "Item fusion", scores[turn])
            )
        elif entry == "simulated_peer" and "peers" in decisions and message.peer_number in (1, 2):
            tags.append(
                tag("Peer Collaboration Agent", "Simulated peer {{0}}", message.peer_number)
            )
        elif entry == "reflection" and "reflection" in decisions:
            tags.append(
                tag(
                    "Reflection Agent",
                    "Closing reflection" if action == "final_submission" else "Self-explanation",
                )
            )
        if tags:
            result[message.id] = tags
    return result
