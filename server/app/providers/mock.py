import hashlib
import io

from PIL import Image, ImageDraw
from pydantic import BaseModel

from app.agents.discovery_schemas import (
    Attributes,
    Evidence,
    FacetEvidence,
    Facets,
    FusedCreation,
    Lineage,
    PhotoCreation,
    Relevance,
)
from app.agents.schemas import (
    ArtifactDraft,
    DimensionScore,
    DraftCalibration,
    DraftName,
    FusionConcept,
    GuessVerdict,
    ImageAssessment,
    ItemDescription,
    Offer,
    ScoreCard,
    TutorReply,
)
from app.providers.base import ImagePart, ImageResult, LLMResult, TextPart

_DESCRIPTION = (
    "A plain everyday object photographed against a quiet background. "
    "The form is simple, the surface is matte, and there is no writing "
    "that identifies a person. It could sit on a kitchen shelf or a market stall."
)


def _image_hash(parts: list[TextPart | ImagePart]) -> str:
    digest = hashlib.sha256()
    for part in parts:
        if isinstance(part, ImagePart):
            digest.update(part.data)
        else:
            digest.update(part.text.encode())
    return digest.hexdigest()


def _text(parts: list[TextPart | ImagePart]) -> str:
    return "\n".join(part.text for part in parts if isinstance(part, TextPart))


def _overlap(haystack: str, needle: str) -> float:
    words = [word for word in needle.casefold().split() if len(word) > 3]
    if not words:
        return 4.0
    hits = sum(1 for word in words if word in haystack.casefold())
    return round(min(10.0, 10 * hits / len(words)), 1)


class MockLLM:
    model_id = "mock-text"

    async def generate_json(
        self,
        *,
        system: str,
        parts: list[TextPart | ImagePart],
        schema: type[BaseModel],
        temperature: float,
        seed: int | None,
        timeout_s: float,
    ) -> LLMResult[BaseModel]:
        del temperature, seed, timeout_s
        digest = _image_hash(parts)
        value = self._value(schema, system, parts, digest)
        return LLMResult(
            value=value,
            model_id=self.model_id,
            latency_ms=5,
            input_tokens=len(system) // 4,
            output_tokens=40,
            est_cost_usd=0.0,
        )

    def _value(
        self,
        schema: type[BaseModel],
        system: str,
        parts: list[TextPart | ImagePart],
        digest: str,
    ) -> BaseModel:
        from app.agents.tutoring import PROMPTS, Diagnosis, Gate, Peers, Probes, Utterance

        text = _text(parts)
        if schema is Probes:
            return Probes(
                questions=[
                    "What do you already know about this topic?",
                    "How might an everyday object illustrate that idea?",
                ]
            )
        if schema is Diagnosis:
            return Diagnosis(
                level="SOME_KNOWLEDGE",
                rationale="The learner proposed an example.",
                misconceptions=[],
            )
        if schema is Gate:
            import json

            state = json.loads(parts[0].text) if isinstance(parts[0], TextPart) else {}
            from typing import Literal

            route: Literal["fresh", "skip", "reuse"] = (
                "skip"
                if state.get("action") != "question"
                else ("reuse" if state.get("recent_readings") else "fresh")
            )
            return Gate(route=route, rationale="Use relevant reading for a factual question.")
        if schema is Peers:
            return Peers(perspectives=["Could its material matter?", "How might its use matter?"])
        if schema is Utterance:
            if system == PROMPTS["refine"]:
                return Utterance(text="material use tradition")
            return Utterance(text="Which feature of your creation best supports your idea?")
        if schema in (PhotoCreation, FusedCreation):
            attrs = Attributes(
                function="counting", material="paper", appearance="marked", context="desk"
            )
            if schema is PhotoCreation:
                return PhotoCreation(
                    valid=True,
                    reason=None,
                    title="Marked Object",
                    description=_DESCRIPTION,
                    attributes=attrs,
                )
            return FusedCreation(
                title="Counting Board",
                description=_DESCRIPTION,
                attributes=attrs,
                lineage=Lineage(
                    from_a="ruled rows",
                    from_b="movable counters",
                    integrating_idea="place counters in rows",
                ),
                image_prompt="Counting board with rows and counters on a plain background.",
            )
        if schema is Relevance:
            evidence = FacetEvidence(matched=["visible marks"], partial=[], missing=[])
            return Relevance(
                evidence=Evidence(conceptual=evidence, cultural=evidence, visual=evidence),
                reasoning="Mock calibration",
                scores=Facets(conceptual=7, cultural=4, visual=5),
                confidence="medium",
                flags=[],
            )
        if schema is ItemDescription:
            titles = ("Ceramic Tea Mug", "Woven Basket", "Paper Lantern", "Metal Pot Lid")
            title = titles[int(digest[:2], 16) % len(titles)]
            return ItemDescription(
                subject_type="object",
                contains_person=False,
                unsafe=False,
                title=title,
                materials=["ceramic"] if "Mug" in title else ["mixed"],
                markings=[],
                visible_text=[],
                visual_features=["handheld", "matte surface"],
                likely_function="holding or covering something in a kitchen",
                description=_DESCRIPTION,
            )
        if schema is ScoreCard or schema is ImageAssessment:
            blob = f"{system}\n{text}"
            card = ScoreCard(
                conceptual=DimensionScore(evidence=["shared use"], score=_overlap(blob, text)),
                cultural=DimensionScore(
                    evidence=["place and practice"],
                    score=_overlap(blob, system),
                ),
                visual=DimensionScore(evidence=["form and material"], score=4.0),
            )
            if schema is ScoreCard:
                return card
            return ImageAssessment(overall=card, components=[])
        if schema is TutorReply:
            return TutorReply(
                text="Look at how it is used, not only at what it is made from.",
                level=1,
                dimension="conceptual",
                question="What would someone carry or cook with this?",
            )
        if schema is FusionConcept:
            return FusionConcept(
                title="Combined Household Object",
                description=_DESCRIPTION,
                materials=["ceramic", "bamboo"],
                image_prompt="single object, centred, no people, no text",
                rationale="The two objects share a household use.",
            )
        if schema is GuessVerdict:
            folded = "".join(text.casefold().split())
            named = "".join(system.casefold().split())
            correct = bool(folded) and folded in named
            return GuessVerdict(
                correct=correct,
                method="llm",
                confidence=0.8 if correct else 0.2,
            )
        if schema is Offer:
            return Offer(
                give_item="item",
                want_item="item",
                pitch="I would trade something from the kitchen for this.",
            )
        if schema is ArtifactDraft:
            return _artifact_draft()
        raise ValueError(f"mock provider has no sample for {schema.__name__}")


def _artifact_draft() -> ArtifactDraft:
    summary = (
        "A small lidded cylinder keeps dried leaves fresh beside the kettle in a "
        "neighbourhood cafe. Staff open it, take one scoop, and shut it again so the "
        "aroma stays in the metal. Years of that motion leave dents. A paper label "
        "names the blend when the paper survives the steam. Customers never carry this "
        "container home. It is a working store tool, known by the round lid and the "
        "scoop left across the top, and the kitchen refills it through the afternoon "
        "service so the next pot tastes the same as the first."
    )
    return ArtifactDraft(
        name=DraftName(en="Harbour tea caddy", zh_hant="茶葉罐"),
        aliases=["leaf tin"],
        theme="food-culture",
        profile={
            "conceptual": ["a shop tin for dried leaves", "opened and shut for each pot"],
            "cultural": ["a neighbourhood cafe tool", "refilled through the afternoon"],
            "visual": ["a short lidded cylinder", "dents and a paper label"],
            "materials": ["tinplate", "paper label"],
        },
        clue_ladder=[
            "I stay in the shop and never leave with a customer.",
            "Someone opens me, takes a scoop, and shuts me at once.",
            "I am a short cylinder and my lid has to fit tight.",
            "A paper label on my side names a blend, when the paper lasts.",
            "I sit beside the kettle, dented from being opened all day.",
        ],
        calibration=[
            DraftCalibration(
                item="glass jar",
                expected={"conceptual": 3, "cultural": 1, "visual": 2},
            ),
            DraftCalibration(
                item="sugar bowl",
                expected={"conceptual": 4, "cultural": 2, "visual": 3},
            ),
            DraftCalibration(
                item="lidded shop tin",
                expected={"conceptual": 8, "cultural": 6, "visual": 7},
            ),
        ],
        probe_hints=["kettle", "scoop", "paper label"],
        summary=summary,
        image_prompt="a small lidded metal tin on a cafe shelf, no people, no text",
    )


class MockImageGen:
    model_id = "mock-image"

    async def render(
        self,
        *,
        prompt: str,
        size: str = "1024x1024",
        timeout_s: float,
    ) -> ImageResult:
        del size, timeout_s
        digest = hashlib.sha256(prompt.encode()).hexdigest()
        color = tuple(int(digest[index : index + 2], 16) for index in (0, 2, 4))
        image = Image.new("RGB", (256, 256), color)
        drawing = ImageDraw.Draw(image)
        drawing.text((16, 120), prompt[:40], fill=(255, 255, 255))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=85)
        return ImageResult(
            data=buffer.getvalue(),
            model_id=self.model_id,
            latency_ms=5,
            est_cost_usd=0.0,
        )
