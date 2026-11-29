import asyncio
import json
import sys
import threading
from pathlib import Path

import pytest
from app.agents.schemas import ImageAssessment, ItemDescription
from app.api.errors import APIError
from app.providers.base import TextPart
from app.providers.mlx_local import MLXLLM, MLXImage, UnreadableReply


def _item() -> dict[str, object]:
    return {
        "subject_type": "object",
        "contains_person": False,
        "unsafe": False,
        "title": "Ceramic Tea Mug",
        "materials": ["ceramic"],
        "markings": [],
        "visible_text": [],
        "visual_features": ["handle"],
        "likely_function": "holding a drink",
        "description": _DESCRIPTION,
    }


_DESCRIPTION = (
    "A thick ceramic mug with a sturdy handle and a plain matte glaze, "
    "photographed on a wooden table in ordinary daylight with no writing."
)


@pytest.mark.asyncio
async def test_a_local_runner_returns_structured_json() -> None:
    item = {
        "subject_type": "object",
        "contains_person": False,
        "unsafe": False,
        "title": "Ceramic Tea Mug",
        "materials": ["ceramic"],
        "markings": [],
        "visible_text": [],
        "visual_features": ["handle"],
        "likely_function": "holding a drink",
        "description": _DESCRIPTION,
    }
    provider = MLXLLM("local-vlm", runner=lambda _system: json.dumps(item))
    result = await provider.generate_json(
        system="describe",
        parts=[TextPart(text="photo")],
        schema=ItemDescription,
        temperature=0.2,
        seed=None,
        timeout_s=30,
    )
    assert result.value.title == "Ceramic Tea Mug"
    assert result.model_id == "local-vlm"


@pytest.mark.asyncio
async def test_a_model_call_leaves_the_server_free_for_other_requests(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.providers.mlx_local as adapter

    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    release = threading.Event()
    order: list[str] = []

    def slow(_model: str, _payload: dict[str, object], _timeout_s: float) -> str:
        loop.call_soon_threadsafe(started.set)
        release.wait(timeout=2)
        order.append("model")
        return json.dumps(_item())

    monkeypatch.setattr(adapter, "_vlm_request", slow)
    provider = MLXLLM("local-vlm")

    async def browse_inventory() -> None:
        await asyncio.wait_for(started.wait(), timeout=2)
        order.append("inventory")
        release.set()

    model = asyncio.create_task(
        provider.generate_json(
            system="describe",
            parts=[TextPart(text="photo")],
            schema=ItemDescription,
            temperature=0,
            seed=None,
            timeout_s=5,
        )
    )
    await browse_inventory()
    result = await model
    assert result.value.title == "Ceramic Tea Mug"
    assert order == ["inventory", "model"]


@pytest.mark.asyncio
async def test_missing_mlx_is_a_clear_error(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.providers.mlx_local as adapter

    monkeypatch.setattr(
        adapter,
        "vlm_command",
        lambda _model: [
            sys.executable,
            "-c",
            "import sys; sys.stderr.write('The local MLX extra is not installed\\n'); sys.exit(1)",
        ],
    )
    provider = MLXLLM("local-vlm")
    with pytest.raises(APIError) as caught:
        await provider.generate_json(
            system="describe",
            parts=[],
            schema=ItemDescription,
            temperature=0,
            seed=None,
            timeout_s=1,
        )
    assert caught.value.code == "AI_UNAVAILABLE"


def test_importing_the_adapter_does_not_load_mlx() -> None:
    import sys

    import app.providers.mlx_local as adapter

    assert "mlx_vlm" not in sys.modules
    assert "mflux" not in sys.modules
    source = Path(adapter.__file__).read_text(encoding="utf-8")
    assert "import mlx_vlm" not in source
    assert "import mflux" not in source


@pytest.mark.asyncio
async def test_a_fake_worker_answers_and_a_timeout_kills_the_child(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.providers.mlx_local as adapter

    script = (
        "import json,sys\n"
        "print(json.dumps({'ready': True}), flush=True)\n"
        "for line in sys.stdin:\n"
        "    job=json.loads(line)\n"
        "    print(json.dumps({'id': job['id'], 'text': job['texts'][0]}), flush=True)\n"
    )
    monkeypatch.setattr(
        adapter,
        "vlm_command",
        lambda _model: [sys.executable, "-c", script],
    )
    provider = MLXLLM("local-vlm")
    result = await provider.generate_json(
        system="describe",
        parts=[TextPart(text=json.dumps(_item()))],
        schema=ItemDescription,
        temperature=0,
        seed=None,
        timeout_s=5,
    )
    assert result.value.title == "Ceramic Tea Mug"
    assert adapter.vlm_is_alive()
    adapter.release_local_models()

    monkeypatch.setattr(
        adapter,
        "vlm_command",
        lambda _model: [sys.executable, "-c", "import time; time.sleep(30)"],
    )
    with pytest.raises(APIError) as caught:
        await provider.generate_json(
            system="describe",
            parts=[TextPart(text="photo")],
            schema=ItemDescription,
            temperature=0,
            seed=None,
            timeout_s=0.4,
        )
    assert caught.value.code == "AI_UNAVAILABLE"
    assert not adapter.vlm_is_alive()


@pytest.mark.asyncio
async def test_a_fusion_image_uses_its_own_worker(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.providers.mlx_local as adapter

    picture = b"\xff\xd8\xff\xd9"
    script = (
        "import json,sys,base64\n"
        "print(json.dumps({'ready': True}), flush=True)\n"
        "for line in sys.stdin:\n"
        "    if not line.strip():\n"
        "        continue\n"
        "    json.loads(line)\n"
        "    encoded = base64.b64encode(" + repr(picture) + ").decode()\n"
        "    print(json.dumps({'jpeg_b64': encoded}), flush=True)\n"
    )
    vlm_script = (
        "import json,sys\n"
        "print(json.dumps({'ready': True}), flush=True)\n"
        "for line in sys.stdin:\n"
        "    job=json.loads(line)\n"
        "    print(json.dumps({'id': job['id'], 'text': job['texts'][0]}), flush=True)\n"
    )
    monkeypatch.setattr(adapter, "vlm_command", lambda _model: [sys.executable, "-c", vlm_script])
    monkeypatch.setattr(adapter, "flux_command", lambda _model: [sys.executable, "-c", script])
    provider = MLXLLM("local-vlm")
    await provider.generate_json(
        system="describe",
        parts=[TextPart(text=json.dumps(_item()))],
        schema=ItemDescription,
        temperature=0,
        seed=None,
        timeout_s=5,
    )
    image = MLXImage("flux2-klein-4b")
    rendered = await image.render(prompt="a paper lantern", timeout_s=5)
    assert rendered.data == picture
    assert adapter.vlm_is_alive()
    assert adapter.flux_is_alive()
    adapter.release_local_models()


@pytest.mark.asyncio
async def test_a_progress_line_does_not_hide_the_ready_message(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.providers.mlx_local as adapter

    picture = b"\xff\xd8\xff\xd9"
    script = (
        "import json,sys,base64\n"
        "print('Downloading model from HuggingFace: example/flux...', flush=True)\n"
        "print(json.dumps({'ready': True}), flush=True)\n"
        "for line in sys.stdin:\n"
        "    if not line.strip():\n"
        "        continue\n"
        "    json.loads(line)\n"
        "    encoded = base64.b64encode(" + repr(picture) + ").decode()\n"
        "    print(json.dumps({'jpeg_b64': encoded}), flush=True)\n"
    )
    monkeypatch.setattr(adapter, "flux_command", lambda _model: [sys.executable, "-c", script])
    image = MLXImage("flux2-klein-4b")
    rendered = await image.render(prompt="a paper lantern", timeout_s=5)
    assert rendered.data == picture
    adapter.release_local_models()


@pytest.mark.asyncio
async def test_each_fusion_image_gets_a_new_seed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.providers.mlx_local as adapter

    seeds = iter([11, 22])
    monkeypatch.setattr(adapter, "_image_seed", lambda: next(seeds))
    script = (
        "import json,sys,base64\n"
        "print(json.dumps({'ready': True}), flush=True)\n"
        "for line in sys.stdin:\n"
        "    if not line.strip():\n"
        "        continue\n"
        "    job=json.loads(line)\n"
        "    encoded=base64.b64encode(str(job['seed']).encode()).decode()\n"
        "    print(json.dumps({'jpeg_b64': encoded}), flush=True)\n"
    )
    monkeypatch.setattr(adapter, "flux_command", lambda _model: [sys.executable, "-c", script])
    image = MLXImage("flux2-klein-4b")
    first = await image.render(prompt="a paper lantern", timeout_s=5)
    second = await image.render(prompt="a bamboo steamer", timeout_s=5)
    assert first.data == b"11"
    assert second.data == b"22"
    adapter.release_local_models()


def test_queued_jobs_run_in_arrival_order() -> None:
    import threading
    import time

    import app.providers.mlx_local as adapter

    order: list[str] = []

    def first() -> str:
        order.append("first-start")
        time.sleep(0.2)
        order.append("first-end")
        return "first"

    def second() -> str:
        order.append("second")
        return "second"

    results: list[str] = []
    earlier = threading.Thread(target=lambda: results.append(adapter.submit(first)))
    earlier.start()
    time.sleep(0.05)
    later = threading.Thread(target=lambda: results.append(adapter.submit(second)))
    later.start()
    earlier.join()
    later.join()
    assert order == ["first-start", "first-end", "second"]
    assert sorted(results) == ["first", "second"]


def test_startup_loads_qwen_before_flux(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.providers.mlx_local as adapter
    from app.config import load_settings

    settings = load_settings()
    local = settings.model_copy(
        update={"providers": {**settings.providers, "curator": "mlx", "image": "mock"}}
    )
    seen: list[str] = []
    monkeypatch.setattr(adapter, "_ensure_vlm", lambda model, _timeout: seen.append(f"vlm:{model}"))
    monkeypatch.setattr(
        adapter, "_ensure_flux", lambda model, _timeout: seen.append(f"flux:{model}")
    )
    adapter.warm_local_models(local)
    assert seen == [
        f"vlm:{settings.models['mlx_text']}",
        f"flux:{settings.models['mlx_image']}",
    ]


def test_a_mock_server_does_not_load_local_models(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.providers.mlx_local as adapter
    from app.config import load_settings

    settings = load_settings()
    mock = settings.model_copy(update={"providers": {role: "mock" for role in settings.providers}})
    seen: list[str] = []
    monkeypatch.setattr(adapter, "_ensure_vlm", lambda model, _timeout: seen.append(model))
    monkeypatch.setattr(adapter, "_ensure_flux", lambda model, _timeout: seen.append(model))
    adapter.warm_local_models(mock)
    assert seen == []


@pytest.mark.asyncio
async def test_a_fenced_short_reply_is_kept() -> None:
    body = {
        "subject_type": "object",
        "contains_person": False,
        "unsafe": False,
        "title": "A" * 80,
        "materials": ["ceramic"],
        "markings": [],
        "visible_text": [],
        "visual_features": ["handle"],
        "likely_function": "holding a drink",
        "description": "A mug.",
    }
    wrapped = "Here it is:\n```json\n" + json.dumps(body) + "\n```"
    provider = MLXLLM("local-vlm", runner=lambda _system: wrapped)
    result = await provider.generate_json(
        system="describe",
        parts=[TextPart(text="photo")],
        schema=ItemDescription,
        temperature=0,
        seed=None,
        timeout_s=5,
    )
    assert len(result.value.title) == 60
    assert len(result.value.description) >= 120
    assert result.value.contains_person is False


@pytest.mark.asyncio
async def test_a_looser_object_reply_is_accepted() -> None:
    body = {
        "subjectType": "Item",
        "contains_person": "false",
        "unsafe": "no",
        "title": "Tea glass",
        "materials": "glass",
        "description": "A pale tan drink.",
    }
    provider = MLXLLM("local-vlm", runner=lambda _system: json.dumps(body))
    result = await provider.generate_json(
        system="describe",
        parts=[TextPart(text="photo")],
        schema=ItemDescription,
        temperature=0,
        seed=None,
        timeout_s=5,
    )
    assert result.value.subject_type == "object"
    assert result.value.contains_person is False
    assert result.value.unsafe is False
    assert result.value.materials == ["glass"]


@pytest.mark.asyncio
async def test_a_face_stays_a_person() -> None:
    body = {
        "subject_type": "face",
        "contains_person": True,
        "unsafe": False,
        "title": "Portrait",
        "description": "A person's face.",
    }
    provider = MLXLLM("local-vlm", runner=lambda _system: json.dumps(body))
    result = await provider.generate_json(
        system="describe",
        parts=[TextPart(text="photo")],
        schema=ItemDescription,
        temperature=0,
        seed=None,
        timeout_s=5,
    )
    assert result.value.subject_type == "person"
    assert result.value.contains_person is True


@pytest.mark.asyncio
async def test_a_missing_safety_flag_is_still_rejected() -> None:
    body = {
        "subject_type": "object",
        "unsafe": False,
        "title": "Mug",
        "materials": [],
        "markings": [],
        "visible_text": [],
        "visual_features": [],
        "likely_function": "holding",
        "description": "A mug on a table.",
    }
    provider = MLXLLM("local-vlm", runner=lambda _system: json.dumps(body))
    with pytest.raises(UnreadableReply) as caught:
        await provider.generate_json(
            system="describe",
            parts=[TextPart(text="photo")],
            schema=ItemDescription,
            temperature=0,
            seed=None,
            timeout_s=5,
        )
    assert "Mug" in caught.value.raw


@pytest.mark.asyncio
async def test_extra_components_are_cut_to_four() -> None:
    body = _item()
    body["components"] = [
        {"title": f"Part {index}", "description": "One thing in the frame."} for index in range(6)
    ]
    provider = MLXLLM("local-vlm", runner=lambda _system: json.dumps(body))
    result = await provider.generate_json(
        system="describe",
        parts=[TextPart(text="photo")],
        schema=ItemDescription,
        temperature=0,
        seed=None,
        timeout_s=5,
    )
    assert isinstance(result.value, ItemDescription)
    titles = [part.title for part in result.value.components]
    assert titles == [f"Part {index}" for index in range(4)]


@pytest.mark.asyncio
async def test_a_flat_score_card_counts_as_the_overall_card() -> None:
    body = {
        "conceptual": {"evidence": ["tiles"], "score": 8},
        "cultural": {"evidence": ["game"], "score": 7},
        "visual": {"evidence": ["green"], "score": 6},
    }
    provider = MLXLLM("local-vlm", runner=lambda _system: json.dumps(body))
    result = await provider.generate_json(
        system="score",
        parts=[TextPart(text="photo")],
        schema=ImageAssessment,
        temperature=0,
        seed=None,
        timeout_s=5,
    )
    assert isinstance(result.value, ImageAssessment)
    assert result.value.components == []
    assert result.value.overall.conceptual.score == 8
