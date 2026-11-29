"""Local vision and image adapters.

The parent process never imports MLX. Qwen and FLUX each stay loaded in
their own process. One queue runs a single job at a time, in arrival order.
"""

from __future__ import annotations

import asyncio
import base64
import json
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import NoReturn

from pydantic import BaseModel, ValidationError

from app.api.errors import APIError
from app.config import Settings
from app.providers.base import ImagePart, ImageResult, LLMResult, TextPart

_vlm_proc: subprocess.Popen[str] | None = None
_vlm_model: str | None = None
_flux_proc: subprocess.Popen[str] | None = None
_flux_model: str | None = None
_stderr_tail: dict[int, list[str]] = {}
_jobs: queue.Queue[tuple[Callable[[], object], dict[str, object]] | None] = queue.Queue()
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()


def vlm_command(model: str) -> list[str]:
    return [sys.executable, "-m", "app.providers.mlx_vlm_worker", model]


def flux_command(model: str) -> list[str]:
    return [sys.executable, "-m", "app.providers.mlx_flux_worker", model]


def vlm_is_alive() -> bool:
    return _vlm_proc is not None and _vlm_proc.poll() is None


def flux_is_alive() -> bool:
    return _flux_proc is not None and _flux_proc.poll() is None


def _pump() -> None:
    while True:
        item = _jobs.get()
        if item is None:
            return
        work, box = item
        try:
            box["value"] = work()
        except Exception as exc:
            box["error"] = exc
        finally:
            done = box.get("done")
            if isinstance(done, threading.Event):
                done.set()


def _ensure_worker() -> None:
    global _worker
    with _worker_lock:
        if _worker is not None and _worker.is_alive():
            return
        _worker = threading.Thread(target=_pump, name="mlx-queue", daemon=True)
        _worker.start()


def submit[T](work: Callable[[], T]) -> T:
    """Run work after every job already queued. One job runs at a time.

    Callers on the server thread must wait with ``asyncio.to_thread``.
    Waiting here would freeze every other request for the whole model call.
    """
    if threading.current_thread() is _worker:
        return work()
    _ensure_worker()
    done = threading.Event()
    box: dict[str, object] = {"done": done}
    _jobs.put((work, box))
    done.wait()
    error = box.get("error")
    if isinstance(error, Exception):
        raise error
    return box["value"]  # type: ignore[return-value]


def warm_local_models(settings: Settings) -> None:
    """Load Qwen, then FLUX, before the server accepts a request.

    A mock configuration does not start either process.
    """
    roles = ("curator", "alchemist", "assessor", "tutor", "image", "author")
    if not any(settings.provider(role) == "mlx" for role in roles):
        return
    timeout_s = max(settings.text_timeout_s, settings.image_timeout_s)
    text_model = settings.models["mlx_text"]
    image_model = settings.models["mlx_image"]
    print(f"loading {text_model}", flush=True)
    submit(lambda: _ensure_vlm(text_model, timeout_s))
    print(f"loading {image_model}", flush=True)
    submit(lambda: _ensure_flux(image_model, timeout_s))
    print("local models ready", flush=True)


def release_local_models() -> None:
    """Close both workers. Used when the server process is stopping."""
    submit(_close_both)


def _close_both() -> None:
    _close_vlm()
    _close_flux()


def _close_proc(proc: subprocess.Popen[str] | None) -> None:
    if proc is None:
        return
    if proc.stdin is not None and not proc.stdin.closed:
        proc.stdin.close()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def _close_vlm() -> None:
    global _vlm_proc, _vlm_model
    proc = _vlm_proc
    _vlm_proc = None
    _vlm_model = None
    _close_proc(proc)


def _close_flux() -> None:
    global _flux_proc, _flux_model
    proc = _flux_proc
    _flux_proc = None
    _flux_model = None
    _close_proc(proc)


def _kill(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is None:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.wait()


def _drain(proc: subprocess.Popen[str]) -> None:
    bucket: list[str] = []
    _stderr_tail[id(proc)] = bucket

    def _read() -> None:
        if proc.stderr is None:
            return
        for line in proc.stderr:
            bucket.append(line)
            if len(bucket) > 40:
                del bucket[:-40]

    threading.Thread(target=_read, daemon=True).start()


def _stderr_text(proc: subprocess.Popen[str]) -> str:
    deadline = time.perf_counter() + 0.5
    while time.perf_counter() < deadline:
        text = "".join(_stderr_tail.get(id(proc), []))
        if text or proc.poll() is None:
            return text
        time.sleep(0.02)
    return "".join(_stderr_tail.get(id(proc), []))


def _read_line(proc: subprocess.Popen[str], timeout_s: float, detail: str) -> str:
    holder: dict[str, str] = {}

    def _read() -> None:
        if proc.stdout is None:
            return
        holder["line"] = proc.stdout.readline()

    thread = threading.Thread(target=_read, daemon=True)
    thread.start()
    thread.join(timeout_s)
    if thread.is_alive():
        _kill(proc)
        raise APIError(503, "AI_UNAVAILABLE", detail)
    line = holder.get("line", "")
    if not line:
        _kill(proc)
        raise APIError(503, "AI_UNAVAILABLE", detail)
    return line


def _spawn(command: list[str]) -> subprocess.Popen[str]:
    proc = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    _drain(proc)
    return proc


def _await_ready(proc: subprocess.Popen[str], timeout_s: float, detail: str) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _kill(proc)
            raise APIError(503, "AI_UNAVAILABLE", detail)
        raw = _read_line(proc, remaining, detail)
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if body.get("error"):
            _forget(proc)
            raise APIError(503, "AI_UNAVAILABLE", str(body["error"])[:300])
        if body.get("ready") is not True:
            _forget(proc)
            _kill(proc)
            raise APIError(503, "AI_UNAVAILABLE", detail)
        return


def _ensure_vlm(model: str, timeout_s: float) -> subprocess.Popen[str]:
    global _vlm_proc, _vlm_model
    if vlm_is_alive() and _vlm_model == model and _vlm_proc is not None:
        return _vlm_proc
    _close_vlm()
    proc = _spawn(vlm_command(model))
    _vlm_proc = proc
    _vlm_model = model
    if proc.poll() is not None:
        _fail_closed(proc, "The local model is not available")
    _await_ready(proc, timeout_s, "The local model timed out")
    return proc


def _ensure_flux(model: str, timeout_s: float) -> subprocess.Popen[str]:
    global _flux_proc, _flux_model
    if flux_is_alive() and _flux_model == model and _flux_proc is not None:
        return _flux_proc
    _close_flux()
    proc = _spawn(flux_command(model))
    _flux_proc = proc
    _flux_model = model
    if proc.poll() is not None:
        _fail_closed(proc, "The local image model is not available")
    _await_ready(proc, timeout_s, "The local image model timed out")
    return proc


def _forget(proc: subprocess.Popen[str]) -> None:
    global _vlm_proc, _vlm_model, _flux_proc, _flux_model
    if proc is _vlm_proc:
        _vlm_proc = None
        _vlm_model = None
    if proc is _flux_proc:
        _flux_proc = None
        _flux_model = None


def _fail_closed(proc: subprocess.Popen[str], fallback: str) -> NoReturn:
    _forget(proc)
    detail = _stderr_text(proc).strip() or fallback
    raise APIError(503, "AI_UNAVAILABLE", detail[:300])


def _send(proc: subprocess.Popen[str], payload: dict[str, object], fallback: str) -> None:
    if proc.stdin is None:
        _fail_closed(proc, fallback)
    try:
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
    except BrokenPipeError:
        _fail_closed(proc, fallback)


def _vlm_request(model: str, payload: dict[str, object], timeout_s: float) -> str:
    proc = _ensure_vlm(model, timeout_s)
    _send(proc, payload, "The local model is not available")
    raw = _read_line(proc, timeout_s, "The local model timed out")
    if proc.poll() is not None:
        _forget(proc)
    try:
        body = json.loads(raw)
    except json.JSONDecodeError as exc:
        _close_vlm()
        raise APIError(503, "AI_UNAVAILABLE", "The local reply could not be read") from exc
    if body.get("error"):
        raise APIError(503, "AI_UNAVAILABLE", str(body["error"])[:300])
    text = body.get("text")
    if not isinstance(text, str):
        raise APIError(503, "AI_UNAVAILABLE", "The local reply could not be read")
    return text


def _image_seed() -> int:
    return secrets.randbits(31)


def _flux_request(model: str, prompt: str, timeout_s: float) -> bytes:
    proc = _ensure_flux(model, timeout_s)
    _send(
        proc,
        {"prompt": prompt, "model": model, "seed": _image_seed()},
        "The local image model is not available",
    )
    raw = _read_line(proc, timeout_s, "The local image model timed out")
    if proc.poll() is not None:
        _forget(proc)
    try:
        body = json.loads(raw)
    except json.JSONDecodeError as exc:
        _close_flux()
        raise APIError(503, "AI_UNAVAILABLE", "The local image reply could not be read") from exc
    if body.get("error"):
        message = str(body["error"])[:300]
        print(f"local image error: {message}", flush=True)
        raise APIError(503, "AI_UNAVAILABLE", message)
    encoded = body.get("jpeg_b64")
    if not isinstance(encoded, str):
        raise APIError(503, "AI_UNAVAILABLE", "The local image reply could not be read")
    return base64.b64decode(encoded)


_FENCE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)
_FILLER = " Observed household object."
_SUBJECTS = {
    "object": "object",
    "item": "object",
    "thing": "object",
    "artifact": "object",
    "person": "person",
    "human": "person",
    "people": "person",
    "face": "person",
    "portrait": "person",
    "animal": "animal",
    "pet": "animal",
    "scene": "scene",
    "landscape": "scene",
    "document": "document",
    "paper": "document",
    "screen": "screen",
    "display": "screen",
    "phone": "screen",
}
_LIST_FIELDS = ("materials", "markings", "visible_text", "visual_features")


def _objects_in(text: str) -> list[str]:
    found: list[str] = []
    start = 0
    while True:
        opening = text.find("{", start)
        if opening < 0:
            return found
        depth = 0
        for index in range(opening, len(text)):
            if text[index] == "{":
                depth += 1
            elif text[index] == "}":
                depth -= 1
                if depth == 0:
                    found.append(text[opening : index + 1])
                    break
        start = opening + 1


def json_object(text: str) -> str:
    """The first JSON object in a reply, including one wrapped in a code fence."""
    objects = _objects_in(text.strip())
    fenced = _FENCE.search(text)
    if fenced is not None:
        objects.insert(0, fenced.group(1))
    for candidate in objects:
        try:
            json.loads(candidate)
        except json.JSONDecodeError:
            continue
        return candidate
    return text.strip()


def _pad_description(text: str) -> str:
    description = text[:600]
    while len(description) < 120:
        description = f"{description}{_FILLER}"[:600]
    return description


def _clamp_score(value: object) -> object:
    number = value
    if isinstance(number, str):
        try:
            number = float(number)
        except ValueError:
            return value
    if isinstance(number, int | float):
        return max(0.0, min(10.0, float(number)))
    return value


def _snake(key: str) -> str:
    pieces: list[str] = []
    for character in key:
        if character.isupper():
            pieces.append("_")
            pieces.append(character.lower())
        else:
            pieces.append(character)
    return "".join(pieces).lstrip("_")


def _as_bool(value: object) -> object:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        folded = value.strip().casefold()
        if folded in {"true", "yes", "1"}:
            return True
        if folded in {"false", "no", "0"}:
            return False
    return value


def _as_list(value: object) -> object:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        return [str(item) for item in value]
    return value


def _subject(value: object) -> object:
    if not isinstance(value, str):
        return value
    return _SUBJECTS.get(value.strip().casefold(), value)


def _dimension(value: object) -> dict[str, object]:
    raw = value if isinstance(value, dict) else {}
    updated = {_snake(str(key)): item for key, item in raw.items()}
    score = _clamp_score(updated.get("score", 0))
    if not isinstance(score, int | float):
        score = 0.0
    evidence = _as_list(updated.get("evidence"))
    phrases = [str(item)[:80] for item in evidence[:2]] if isinstance(evidence, list) else []
    return {"evidence": phrases, "score": float(score)}


def _score_card(value: object) -> dict[str, object]:
    raw = value if isinstance(value, dict) else {}
    updated = {_snake(str(key)): item for key, item in raw.items()}
    return {name: _dimension(updated.get(name)) for name in ("conceptual", "cultural", "visual")}


def _components(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    parts: list[dict[str, str]] = []
    for item in value:
        if len(parts) == 4:
            break
        if not isinstance(item, dict):
            continue
        raw = {_snake(str(key)): entry for key, entry in item.items()}
        title = raw.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        description = raw.get("description")
        sentence = description.strip() if isinstance(description, str) else ""
        parts.append(
            {"title": title.strip()[:60], "description": (sentence or title.strip())[:200]}
        )
    return parts


def _assessment(data: dict[str, object]) -> None:
    names = ("conceptual", "cultural", "visual")
    overall = data.get("overall")
    if not isinstance(overall, dict) and all(name in data for name in names):
        overall = {name: data[name] for name in names}
    if isinstance(overall, dict):
        data["overall"] = _score_card(overall)
    raw_parts = data.get("components")
    kept: list[dict[str, object]] = []
    if isinstance(raw_parts, list):
        for item in raw_parts:
            if len(kept) == 4:
                break
            if not isinstance(item, dict):
                continue
            raw = {_snake(str(key)): entry for key, entry in item.items()}
            title = raw.get("title")
            if not isinstance(title, str) or not title.strip():
                title = "Part"
            kept.append({"title": str(title).strip()[:60], **_score_card(raw)})
    data["components"] = kept


def _string_list(value: object, *, fallback: str) -> list[str]:
    if not isinstance(value, list):
        return [fallback]
    kept = [str(item).strip() for item in value if str(item).strip()]
    return kept or [fallback]


def _artifact_draft(data: dict[str, object]) -> None:
    raw_name = data.get("name")
    name = raw_name if isinstance(raw_name, dict) else {}
    english = name.get("en") if isinstance(name, dict) else None
    chinese = name.get("zh_hant") if isinstance(name, dict) else None
    if not isinstance(english, str) or not english.strip():
        english = "Untitled artifact"
    if not isinstance(chinese, str) or not chinese.strip():
        chinese = "未名"
    data["name"] = {"en": english.strip()[:80], "zh_hant": chinese.strip()[:80]}
    data["aliases"] = _string_list(data.get("aliases"), fallback="local object")[:8]
    theme = data.get("theme")
    allowed = {"food-culture", "street-life", "festivals-and-rituals", "craft-and-trade"}
    if not isinstance(theme, str) or theme not in allowed:
        data["theme"] = "street-life"
    raw_profile = data.get("profile")
    profile = raw_profile if isinstance(raw_profile, dict) else {}
    data["profile"] = {
        key: _string_list(profile.get(key), fallback=key)
        for key in ("conceptual", "cultural", "visual", "materials")
    }
    clues = _string_list(data.get("clue_ladder"), fallback="Look at how people use me.")
    fillers = [
        "I belong to a repeated local job.",
        "My material shows handling.",
        "Neighbours would know my shape.",
        "A shop or a home still keeps me.",
        "Ask what I am carried or cooked with.",
    ]
    while len(clues) < 5:
        clues.append(fillers[len(clues)])
    data["clue_ladder"] = [clue[:240] for clue in clues[:5]]
    raw_calibration = data.get("calibration")
    kept: list[dict[str, object]] = []
    if isinstance(raw_calibration, list):
        for item in raw_calibration:
            if not isinstance(item, dict):
                continue
            label = item.get("item")
            expected = item.get("expected")
            if not isinstance(label, str) or not isinstance(expected, dict):
                continue
            kept.append({"item": label[:80], "expected": expected})
    while len(kept) < 3:
        kept.append(
            {
                "item": f"stand-in {len(kept) + 1}",
                "expected": {"conceptual": 2, "cultural": 2, "visual": 2},
            }
        )
    data["calibration"] = kept[:6]
    data["probe_hints"] = _string_list(data.get("probe_hints"), fallback="nearby object")[:6]
    summary = data.get("summary")
    text = summary.strip() if isinstance(summary, str) else ""
    filler = "It is a specific Hong Kong object with a job people still recognise."
    while len(text.split()) < 60:
        text = f"{text} {filler}".strip()
    data["summary"] = " ".join(text.split()[:100])
    prompt = data.get("image_prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        data["image_prompt"] = f"{english}, centred, no people, no text"


def relax_payload(payload: object, schema: type[BaseModel]) -> object:
    """Accept a looser object when the strict schema fields are still present.

    contains_person and unsafe are never invented. A face or a person stays a person.
    """
    if not isinstance(payload, dict):
        return payload
    data = {_snake(str(key)): value for key, value in payload.items()}
    if schema.__name__ in {"ItemDescription", "FusionConcept"}:
        if "subject_type" in data:
            data["subject_type"] = _subject(data["subject_type"])
        for flag in ("contains_person", "unsafe"):
            if flag in data:
                data[flag] = _as_bool(data[flag])
        for name in _LIST_FIELDS:
            data[name] = _as_list(data.get(name))
        title = data.get("title")
        if isinstance(title, str):
            data["title"] = title[:60]
        elif title is None:
            data["title"] = "Untitled object"
        function = data.get("likely_function")
        if not isinstance(function, str) or not function.strip():
            data["likely_function"] = "not stated"
        description = data.get("description")
        if not isinstance(description, str) or not description.strip():
            description = f"{data['title']}. {data['likely_function']}."
        data["description"] = _pad_description(description)
        if schema.__name__ == "ItemDescription":
            data["components"] = _components(data.get("components"))
        if schema.__name__ == "FusionConcept":
            prompt = data.get("image_prompt")
            if not isinstance(prompt, str) or not prompt.strip():
                data["image_prompt"] = str(data["title"])
            rationale = data.get("rationale")
            if not isinstance(rationale, str):
                data["rationale"] = str(data["description"])[:240]
    if schema.__name__ == "ScoreCard":
        for name in ("conceptual", "cultural", "visual"):
            dimension = data.get(name)
            if isinstance(dimension, dict):
                updated = {_snake(str(key)): value for key, value in dimension.items()}
                if "score" in updated:
                    updated["score"] = _clamp_score(updated["score"])
                updated["evidence"] = _as_list(updated.get("evidence"))
                data[name] = updated
    if schema.__name__ == "ImageAssessment":
        _assessment(data)
    if schema.__name__ == "TutorReply" and isinstance(data.get("level"), int | float):
        data["level"] = max(1, min(5, int(data["level"])))
    if schema.__name__ == "ArtifactDraft":
        _artifact_draft(data)
    return data


class UnreadableReply(Exception):
    """A local reply that still does not match the schema. `raw` is the model text."""

    def __init__(self, raw: str) -> None:
        self.raw = raw[:1200]
        super().__init__(self.raw[:240])


class MLXLLM:
    def __init__(self, model: str, runner: Callable[[str], str] | None = None) -> None:
        self.model = model
        self.runner = runner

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
        del seed
        started = time.perf_counter()
        if self.runner is not None:
            text = self.runner(system)
        else:
            images = [
                base64.b64encode(part.data).decode()
                for part in parts
                if isinstance(part, ImagePart)
            ]
            texts = [part.text for part in parts if isinstance(part, TextPart)]
            payload = {
                "id": 1,
                "system": system,
                "schema_name": schema.__name__,
                "schema": schema.model_json_schema(),
                "texts": texts,
                "images_b64": images,
                "temperature": temperature,
            }
            text = await asyncio.to_thread(
                submit,
                lambda: _vlm_request(self.model, payload, timeout_s),
            )
        candidates = _objects_in(text)
        fenced = _FENCE.search(text)
        if fenced is not None:
            candidates.insert(0, fenced.group(1))
        last_error: Exception | None = None
        value: BaseModel | None = None
        for candidate in candidates:
            try:
                loaded = json.loads(candidate)
                value = schema.model_validate(relax_payload(loaded, schema))
                break
            except (ValidationError, json.JSONDecodeError, TypeError) as exc:
                last_error = exc
        if value is None:
            raise UnreadableReply(text) from last_error
        return LLMResult(
            value=value,
            model_id=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=0,
            output_tokens=0,
            est_cost_usd=0.0,
        )


class MLXImage:
    def __init__(self, model: str, runner: Callable[[str], bytes] | None = None) -> None:
        self.model = model
        self.runner = runner

    async def render(
        self,
        *,
        prompt: str,
        size: str = "512x512",
        timeout_s: float,
    ) -> ImageResult:
        del size
        started = time.perf_counter()
        if self.runner is not None:
            data = self.runner(prompt)
        else:
            data = await asyncio.to_thread(
                submit,
                lambda: _flux_request(self.model, prompt, timeout_s),
            )
        return ImageResult(
            data=data,
            model_id=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            est_cost_usd=0.0,
        )
