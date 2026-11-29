"""One-shot vision process. It exits when the parent closes stdin."""

from __future__ import annotations

import base64
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, cast


def _clear_metal() -> None:
    import gc

    gc.collect()
    try:
        import mlx.core as mx  # type: ignore[import-not-found, unused-ignore]
    except ImportError:
        return
    mx.clear_cache()
    metal = getattr(mx, "metal", None)
    clear = getattr(metal, "clear_cache", None)
    if clear is not None:
        clear()


def _generate(model: object, processor: object, job: dict[str, object]) -> str:
    from mlx_vlm import generate  # type: ignore[import-not-found, attr-defined, unused-ignore]
    from mlx_vlm.prompt_utils import apply_chat_template  # type: ignore[import-not-found, unused-ignore]

    images: list[str] = []
    encoded = job.get("images_b64")
    if isinstance(encoded, list):
        for item in encoded:
            if not isinstance(item, str):
                continue
            handle = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
            handle.write(base64.b64decode(item))
            handle.close()
            images.append(handle.name)
    texts = job.get("texts")
    if isinstance(texts, list):
        question = "\n".join(text for text in texts if isinstance(text, str))
    else:
        question = ""
    schema = json.dumps(job.get("schema"), ensure_ascii=False)
    system = str(job.get("system", ""))
    prompt_text = (
        f"{system}\nReturn only JSON for {job.get('schema_name')}.\nSchema: {schema}\n{question}"
    )
    config = getattr(model, "config", None)
    formatted = apply_chat_template(
        processor,
        config,
        prompt_text,
        num_images=len(images),
    )
    temperature = job.get("temperature")
    output = generate(
        cast(Any, model),
        cast(Any, processor),
        cast(str, formatted),
        image=images or None,
        temperature=float(temperature) if isinstance(temperature, int | float) else 0.0,
        max_tokens=800,
        verbose=False,
    )
    text = getattr(output, "text", output)
    for path in images:
        Path(path).unlink(missing_ok=True)
    return str(text)


def main() -> None:
    if len(sys.argv) < 2:
        print(json.dumps({"error": "model id missing"}), flush=True)
        raise SystemExit(1)
    model_id = sys.argv[1]
    try:
        from mlx_vlm import load  # type: ignore[import-not-found, attr-defined, unused-ignore]
    except ImportError:
        print(json.dumps({"error": "The local MLX extra is not installed"}), flush=True)
        raise SystemExit(1) from None
    try:
        model, processor = load(model_id)
    except Exception as exc:
        print(json.dumps({"error": f"The local model is not loaded: {exc}"}), flush=True)
        raise SystemExit(1) from None
    print(json.dumps({"ready": True}), flush=True)
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            job = json.loads(line)
            try:
                text = _generate(model, processor, job)
                print(json.dumps({"id": job.get("id", 1), "text": text}), flush=True)
            except Exception as exc:
                print(json.dumps({"id": job.get("id", 1), "error": str(exc)}), flush=True)
    finally:
        _clear_metal()


if __name__ == "__main__":
    main()
