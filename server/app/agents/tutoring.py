"""Round-aware LangGraph tutoring nodes. Durable memory is committed by the caller."""

import asyncio
import json
import re
import tomllib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict, cast

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, StringConstraints

from app.api.errors import APIError
from app.config import Settings
from app.core.ids import uuid7
from app.core.learning_rounds import KnowledgeLevel
from app.db.models import AgentDecision, AICall
from app.providers.base import ImagePart, TextPart
from app.providers.registry import llm_for

PROMPTS = tomllib.loads(
    (Path(__file__).with_name("prompts") / "tutoring.v1.toml").read_text("utf-8")
)


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Probes(BaseModel):
    questions: list[ShortText] = Field(min_length=2, max_length=2)


class Diagnosis(BaseModel):
    level: KnowledgeLevel
    rationale: ShortText
    misconceptions: list[str]


class Utterance(BaseModel):
    text: ShortText


class Gate(BaseModel):
    route: Literal["fresh", "reuse", "skip"]
    rationale: ShortText


class Peers(BaseModel):
    perspectives: list[ShortText] = Field(min_length=2, max_length=2)


class TutorState(TypedDict, total=False):
    action: str
    context: dict[str, Any]
    peers: bool
    reflection: bool
    level: str | None
    directive: str
    route: str
    query: str
    evidence: list[str]
    reply: str
    perspectives: list[str]
    reflection_text: str
    questions: list[str]
    diagnosis: dict[str, Any]


class TutorRun:
    def __init__(
        self,
        settings: Settings,
        turn_id: str,
        readings: dict[str, str],
        previous: list[str],
        attachment: str | None = None,
        picture: bytes | None = None,
        retrieval: Callable[[str, list[AICall], str], list[str]] | None = None,
    ):
        self.retrieval = retrieval
        self.remaining_budget = settings.daily_usd_cap
        self.settings = settings
        self.turn_id = turn_id
        self.readings = readings
        self.previous = [key for key in previous if key in readings]
        self.attachment = attachment
        self.picture = picture
        self.calls: list[AICall] = []
        self.decisions: list[AgentDecision] = []

    def record(
        self, node: str, output: dict[str, Any], ids: list[str], call_id: str | None
    ) -> None:
        self.decisions.append(
            AgentDecision(
                id=uuid7(),
                turn_id=self.turn_id,
                node=node,
                prompt_version="tutoring-v1",
                output=output,
                evidence_ids=ids,
                ai_call_id=call_id,
            )
        )

    async def ask[T: BaseModel](
        self, node: str, schema: type[T], state: TutorState, *, evidence: list[str] | None = None
    ) -> T:
        settings = self.settings
        ids = evidence or []
        content = dict(state)
        content["readings"] = {key: self.readings[key] for key in ids}
        if node == "gate":
            content["recent_readings"] = {key: self.readings[key] for key in self.previous}
        parts: list[TextPart | ImagePart] = [TextPart(text=json.dumps(content, ensure_ascii=False))]
        if node == "answer" and self.attachment:
            parts.append(TextPart(text="Attached item: " + self.attachment))
            if self.picture:
                parts.append(ImagePart(data=self.picture))
        call = AICall(
            id=uuid7(),
            turn_id=self.turn_id,
            agent=node,
            provider=settings.provider("tutor"),
            model_id=settings.model_for("tutor"),
            prompt_version="tutoring-v1",
            temperature=settings.temperatures["tutor"],
            latency_ms=0,
            input_tokens=0,
            output_tokens=0,
            est_cost_usd=0,
            outcome="schema_error",
            created_at=datetime.now(UTC),
        )
        if self.remaining_budget <= 0:
            raise APIError(503, "BUDGET_EXCEEDED", "Today’s AI limit has been reached")
        self.calls.append(call)
        result = await llm_for(settings, "tutor").generate_json(
            system=PROMPTS[node],
            parts=parts,
            schema=schema,
            temperature=call.temperature,
            seed=1,
            timeout_s=settings.text_timeout_s,
        )
        call.model_id, call.latency_ms = result.model_id, result.latency_ms
        call.input_tokens, call.output_tokens, call.est_cost_usd = (
            result.input_tokens,
            result.output_tokens,
            result.est_cost_usd,
        )
        self.remaining_budget -= call.est_cost_usd
        output = schema.model_validate(result.value)
        call.outcome = "ok"
        self.record(node, output.model_dump(), ids, call.id)
        return output

    async def execute(self, initial: TutorState) -> TutorState:
        async def opening(state: TutorState) -> TutorState:
            result = await self.ask("opening", Probes, state, evidence=list(self.readings)[:2])
            return {"questions": result.questions}

        async def assess(state: TutorState) -> TutorState:
            diagnosis = await self.ask("assessment", Diagnosis, state)
            return {"level": diagnosis.level, "diagnosis": diagnosis.model_dump()}

        async def scaffold(state: TutorState) -> TutorState:
            return {"directive": (await self.ask("scaffold", Utterance, state)).text}

        async def gate(state: TutorState) -> TutorState:
            decision = await self.ask("gate", Gate, state)
            route = decision.route
            if route == "reuse" and not self.previous:
                route = "fresh"
            self.decisions[-1].output = decision.model_dump() | {"effective_route": route}
            return {"route": route, "evidence": self.previous if route == "reuse" else []}

        async def refine(state: TutorState) -> TutorState:
            return {"query": (await self.ask("refine", Utterance, state)).text}

        async def retrieve(state: TutorState) -> TutorState:
            if self.retrieval:
                found = await asyncio.to_thread(
                    self.retrieval, state["query"], self.calls, self.turn_id
                )
                ids = [key for key in found if key in self.readings]
                self.record("retrieve", {"query": state["query"], "store": "qdrant"}, ids, None)
                return {"evidence": ids}
            # Existing, unversioned sessions retain their original summary readings.
            terms = set(re.findall(r"\w+", state["query"].casefold()))
            matches = [
                (len(terms.intersection(re.findall(r"\w+", reading.casefold()))), key)
                for key, reading in self.readings.items()
            ]
            ids = [key for count, key in sorted(matches, reverse=True)[:2] if count]
            self.record("retrieve", {"query": state["query"]}, ids, None)
            return {"evidence": ids}

        async def answer(state: TutorState) -> TutorState:
            return {
                "reply": (
                    await self.ask("answer", Utterance, state, evidence=state["evidence"])
                ).text
            }

        async def peers(state: TutorState) -> TutorState:
            return {"perspectives": (await self.ask("peers", Peers, state)).perspectives}

        async def reflection(state: TutorState) -> TutorState:
            return {"reflection_text": (await self.ask("reflection", Utterance, state)).text}

        graph = StateGraph(TutorState)
        graph.add_node("opening", opening)
        graph.add_node("assessment", assess)
        graph.add_node("scaffold", scaffold)
        graph.add_node("gate", gate)
        graph.add_node("refine", refine)
        graph.add_node("retrieve", retrieve)
        graph.add_node("answer", answer)
        graph.add_node("peer_agent", peers)
        graph.add_node("reflect_agent", reflection)
        first = {"opening": "opening", "diagnose": "assessment", "close_round": "assessment"}.get(
            initial["action"], "scaffold"
        )
        graph.add_edge(START, first)
        graph.add_edge("opening", END)
        graph.add_edge("assessment", END if initial["action"] == "close_round" else "scaffold")
        graph.add_edge("scaffold", "gate")
        graph.add_conditional_edges(
            "gate", lambda state: "refine" if state["route"] == "fresh" else "answer"
        )
        graph.add_edge("refine", "retrieve")
        graph.add_edge("retrieve", "answer")
        graph.add_conditional_edges(
            "answer",
            lambda state: (
                "peer_agent" if state["peers"] else "reflect_agent" if state["reflection"] else END
            ),
        )
        graph.add_conditional_edges(
            "peer_agent", lambda state: "reflect_agent" if state["reflection"] else END
        )
        graph.add_edge("reflect_agent", END)
        return cast(TutorState, await graph.compile().ainvoke(initial))
