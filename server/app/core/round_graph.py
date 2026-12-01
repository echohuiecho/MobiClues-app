"""Run a learner action against the same committed round as the tutoring dialogue."""

from dataclasses import dataclass
from typing import Literal, TypedDict, cast, overload

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy.orm import Session

from app.api.schemas import ChatRequest, MessageList, TurnResult
from app.config import Settings
from app.core.discovery import discover
from app.core.tutoring import learning_chat
from app.db.models import Item, Turn
from app.db.models import Session as Game
from app.safety.faces import FaceFinder
from app.safety.pii import TextReader


@dataclass
class DiscoveryInput:
    match: str
    note: str | None
    finder: FaceFinder
    reader: TextReader
    photo: bytes | None = None
    parents: tuple[Item, Item] | None = None


@dataclass
class RoundContext:
    db: Session
    settings: Settings
    game: Game
    turn: Turn
    request: ChatRequest | DiscoveryInput


class RoundState(TypedDict, total=False):
    action: Literal["capture", "fusion", "dialogue"]
    result: TurnResult | MessageList


async def discovery_node(state: RoundState, runtime: Runtime[RoundContext]) -> RoundState:
    ctx = runtime.context
    req = ctx.request
    assert isinstance(req, DiscoveryInput)
    result = await discover(
        ctx.db,
        ctx.settings,
        ctx.game,
        ctx.turn,
        req.match,
        note=req.note,
        finder=req.finder,
        reader=req.reader,
        photo=req.photo,
        parents=req.parents,
    )
    return {"result": result}


async def dialogue_node(state: RoundState, runtime: Runtime[RoundContext]) -> RoundState:
    ctx = runtime.context
    assert isinstance(ctx.request, ChatRequest)
    return {"result": await learning_chat(ctx.db, ctx.settings, ctx.game, ctx.turn, ctx.request)}


graph = StateGraph(RoundState, context_schema=RoundContext)
graph.add_node("capture", discovery_node)
graph.add_node("fusion", discovery_node)
graph.add_node("dialogue", dialogue_node)
graph.add_conditional_edges(START, lambda state: state["action"], ["capture", "fusion", "dialogue"])
for node in ("capture", "fusion", "dialogue"):
    graph.add_edge(node, END)


ROUND_GRAPH = graph.compile()


@overload
async def run_round(
    db: Session, settings: Settings, game: Game, turn: Turn, request: ChatRequest
) -> MessageList: ...


@overload
async def run_round(
    db: Session, settings: Settings, game: Game, turn: Turn, request: DiscoveryInput
) -> TurnResult: ...


async def run_round(
    db: Session, settings: Settings, game: Game, turn: Turn, request: ChatRequest | DiscoveryInput
) -> MessageList | TurnResult:
    ctx = RoundContext(db, settings, game, turn, request)
    state: RoundState = {
        "action": "dialogue"
        if isinstance(request, ChatRequest)
        else "capture"
        if request.photo is not None
        else "fusion"
    }
    output = cast(RoundState, await ROUND_GRAPH.ainvoke(state, context=ctx))
    return output["result"]
