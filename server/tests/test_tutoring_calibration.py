"""Regression cases from the December History conversations. No live provider calls."""

import json
from xml.etree import ElementTree

import pytest
from app.agents.tutoring import (
    ClosingReflection,
    Directive,
    InitialAssessment,
    Judgement,
    Peers,
    Reflection,
    Review,
    TutorRun,
    UpdatedAssessment,
    calibrate_opening,
    calibrate_update,
)
from app.config import get_settings
from app.core.pedagogy import DisclosureRules
from app.db.models import AgentDecision, Assessment, Message, Turn
from app.db.session import get_engine
from app.providers.base import PlainTextReply
from app.providers.mock import MockLLM
from app.safety.photo_advice import SAFE_PHOTO, private_photo_risk, repeats_sensitive_suggestion
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.test_discovery import headers
from tests.test_sessions import _client


def assessment(questions):
    return InitialAssessment(
        label="KNOWLEDGEABLE",
        rationale="Strong understanding.",
        confidence="high",
        misconceptions=[],
        major_misconception=False,
        per_question=[
            Judgement(
                level=q["level"],
                judgement="correct",
                contribution="independent",
                evidence=q["answer"],
                help_given="An everyday situation",
                new_idea="Explains a different case.",
            )
            for q in questions
        ],
    )


def test_help_does_not_erase_independent_transfer():
    questions = [
        dict(level="recall", text="What do you remember?", answer="I don't know"),
        dict(
            level="conceptual",
            text="Think of a picnic. Why plan?",
            supported=True,
            answer="Preparing early means you can solve a problem before supplies run out.",
        ),
        dict(
            level="applied",
            text="Where else does that help?",
            supported=True,
            answer="I freeze extra meals so I can eat when there is no time to cook.",
        ),
    ]
    for change, expected in [
        ({}, "KNOWLEDGEABLE"),
        ({"contribution": "assisted"}, "SOME_KNOWLEDGE"),
        ({"help_given": ""}, "SOME_KNOWLEDGE"),
        ({"new_idea": ""}, "SOME_KNOWLEDGE"),
        ({"evidence": "invented evidence"}, "SOME_KNOWLEDGE"),
    ]:
        result = assessment(questions)
        result.per_question[0].judgement = "no_answer"
        for key, value in change.items():
            setattr(result.per_question[2], key, value)
        calibrate_opening(result, questions)
        assert result.label == expected
    result = assessment(questions)
    result.major_misconception = True
    calibrate_opening(result, questions)
    assert result.label == "SOME_KNOWLEDGE"
    for q in questions:
        q["answer"] = q["text"]
    result = assessment(questions)
    calibrate_opening(result, questions)
    assert result.label == "NO_KNOWLEDGE"


@pytest.mark.parametrize(
    "second,transfer,expected",
    [
        ("A zipper prevents spills", True, "KNOWLEDGEABLE"),
        ("A zipper prevents spills", False, "SOME_KNOWLEDGE"),
        ("Padding protects the contents", True, "SOME_KNOWLEDGE"),
        ("Compare the seams", True, "SOME_KNOWLEDGE"),
        ("I can plan ahead", True, "SOME_KNOWLEDGE"),
        ("A high score", True, "SOME_KNOWLEDGE"),
    ],
)
def test_later_transfer_requires_fresh_learner_evidence(second, transfer, expected):
    context = {
        "text": "Compare the seams",
        "round_evidence": {
            "dialogue": [
                {"role": "user", "type": "probe_answer", "text": "I can plan ahead"},
                {"role": "agent", "type": "answer", "text": "Compare the seams"},
                {"role": "user", "type": "debrief", "text": "Padding protects the contents"},
            ],
            "items": [{"discovery": {"learner_note": "A zipper prevents spills"}}],
        },
    }
    update = UpdatedAssessment(
        label="KNOWLEDGEABLE",
        changed=True,
        evidence=["A high score"],
        independent_evidence=["Padding protects the contents", second],
        independent_transfer=transfer,
        open_misconceptions=[],
        rationale="Improved",
        confidence="high",
    )
    calibrate_update(update, "SOME_KNOWLEDGE", context)
    assert update.label == expected
    assert update.changed == (expected == "KNOWLEDGEABLE")


@pytest.mark.parametrize(
    "concept,application",
    [
        (
            "Maybe so I don't forget my lunch tomorrow?",
            "My lunchbox has a clip so the lid won't fall off.",
        ),
        (
            "Maybe so you don't forget who got something.",
            "I'd draw two dots for each family and compare rows.",
        ),
    ],
)
def test_assisted_diagnosis_reaches_scaffold_and_private_photo_is_replaced(
    tmp_path, monkeypatch, concept, application
):
    original = MockLLM._value
    levels = []

    def simulate(provider, schema, system, parts, digest):
        result = original(provider, schema, system, parts, digest)
        if schema is InitialAssessment:
            block = ElementTree.fromstring("<root>" + parts[0].text + "</root>")
            questions = json.loads(block.findtext("turn_data"))["probe_evidence"]["questions"]
            assert [q["answer"] for q in questions] == ["I don't know", concept, application]
            assert questions[1]["supported"]
            result = assessment(questions)
            result.per_question[0].judgement = "no_answer"
            result.per_question[1].judgement = "partial"
            result.per_question[1].contribution = "assisted"
        if schema is Directive:
            block = ElementTree.fromstring("<root>" + parts[0].text + "</root>")
            diagnosis = json.loads(block.findtext("turn_data"))["diagnosis"]
            if diagnosis:
                levels.append(diagnosis["level"])
        if schema is PlainTextReply:
            result.text = "Start with a school ID badge or uniform. Photograph one now."
        if schema is Peers:
            result.turns[0].text = "拍下你的學生證好嗎？"
            result.turns[1].text = "What could a plain cup represent?"
        if schema is Reflection:
            result.text = "Could you upload a picture of your passport?"
        if schema is Review:
            assert "Photo privacy" in system
            assert all(result.allowed)  # Simulate an overly permissive reviewer.
        return result

    monkeypatch.setattr(MockLLM, "_value", simulate)
    client = _client(tmp_path, monkeypatch)
    client.post("/v1/consent")
    start = client.post(
        "/v1/sessions", json={"workflow": "learning_v1"}, headers=headers("open", 1)
    )
    route = "/v1/sessions/" + start.json()["id"] + "/messages"
    for i, text in enumerate(["I don't know", concept, application], 1):
        reply = client.post(route, json={"text": text}, headers=headers(str(i), i))
        assert reply.status_code == 200, reply.text
    assert reply.json()["messages"][-1]["text"] == SAFE_PHOTO
    assert levels == ["SOME_KNOWLEDGE"]
    with Session(get_engine()) as db:
        saved = db.scalars(select(Assessment)).one()
        trace = (
            db.scalars(select(AgentDecision).where(AgentDecision.node == "assessment")).one().output
        )
        assert trace["proposed_label"] == "KNOWLEDGEABLE"
        assert saved.level == trace["label"] == "SOME_KNOWLEDGE"
        assert trace["confidence"] == "medium"
        assert trace["per_question"][1]["contribution"] == "assisted"
    options = {"text": "Compare these ideas", "peers": True, "reflection": True}
    reply = client.post(route, json=options, headers=headers("compare", 4))
    assert reply.status_code == 200, reply.text
    assert "plain cup" in reply.text
    # Simulate a pre-upgrade message and its saved replay. Both reads must filter it.
    with Session(get_engine()) as db:
        row = db.get_one(Message, reply.json()["messages"][-1]["id"])
        row.text = "Photograph your school ID badge."
        turn = db.get_one(Turn, row.turn_id)
        replay = json.loads(json.dumps(turn.response_json))
        replay["body"]["messages"][-1]["text"] = row.text
        turn.response_json = replay
        db.commit()
    for response in [
        reply,
        client.get(route),
        client.post(route, json=options, headers=headers("compare", 4)),
    ]:
        assert all(
            word not in response.text for word in ["badge", "學生證", "passport", "proposed_label"]
        )


def test_photo_privacy_covers_examples_and_indirect_suggestions():
    rules = DisclosureRules([], [], {})
    for text in [
        "Try an ID-badge.",
        "Photograph a shipping label",
        "Take a photo of your classmates.",
        "拍下你的護照",
        "Use me@example.com",
    ]:
        assert not rules.permits(text)
        assert rules.fallback(text, "") != text
    assert repeats_sensitive_suggestion("Photograph that next.", "Can I use my student card?")
    assert not private_photo_risk(SAFE_PHOTO)
    assert rules.permits("Draw tally marks on blank paper. What does each row represent?")
    assert rules.permits("I'd like to explore how games represent social identity.")


async def test_reveal_preserves_secrecy_exception_but_protects_photo_privacy(monkeypatch):
    original = MockLLM._value

    def simulate(provider, schema, system, parts, digest):
        if schema is ClosingReflection:
            return ClosingReflection(
                prompt_type="consolidation", text="Can you photograph a school ID?"
            )
        return original(provider, schema, system, parts, digest)

    monkeypatch.setattr(MockLLM, "_value", simulate)
    run = TutorRun(get_settings(), "test", {}, [])
    result = await run.execute(
        {
            "action": "reveal",
            "context": {
                "track": "History",
                "round": 3,
                "riddle": "A clue",
                "artifact_title": "Revealed",
                "artifact_reference": "Reference",
            },
        }
    )
    assert "school ID" not in result["reflection_text"]
    assert run.decisions[-1].output["allowed"] == [False]
