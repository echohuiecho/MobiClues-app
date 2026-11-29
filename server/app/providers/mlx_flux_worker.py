"""Fusion images for as long as the parent keeps the pipe open.

The model stays loaded between pictures. Metal is cleared only when this
process exits.
"""

from __future__ import annotations

import base64
import io
import json
import secrets
import sys


def _clear_metal() -> None:
    import gc

    gc.collect()
    try:
        import mlx.core as mx  # type: ignore[import-not-found, import-untyped, unused-ignore]
    except ImportError:
        return
    mx.clear_cache()
    metal = getattr(mx, "metal", None)
    clear = getattr(metal, "clear_cache", None)
    if clear is not None:
        clear()


def _model_config(model_name: str) -> object:
    from mflux.models.common.config.model_config import (  # type: ignore[import-not-found, import-untyped, unused-ignore]
        ModelConfig,
    )

    method_name = model_name.replace("-", "_")
    method = getattr(ModelConfig, method_name, None)
    if callable(method):
        return method()
    return ModelConfig.flux2_klein_4b()


def _load(model_name: str) -> object:
    from argparse import Namespace

    from mflux.callbacks.callback_manager import (  # type: ignore[import-not-found, import-untyped, unused-ignore]
        CallbackManager,
    )
    from mflux.models.flux2.latent_creator.flux2_latent_creator import (  # type: ignore[import-not-found, import-untyped, unused-ignore]
        Flux2LatentCreator,
    )
    from mflux.models.flux2.variants.txt2img.flux2_klein import (  # type: ignore[import-not-found, import-untyped, unused-ignore]
        Flux2Klein,
    )

    config = _model_config(model_name)
    flux = Flux2Klein(
        model_config=config,
        quantize=4,
        small_text_encoder="4b" in model_name,
    )
    saver = CallbackManager.register_callbacks(
        args=Namespace(
            low_ram=True,
            vae_tiling=True,
            vae_tile_size=None,
            # 0 never trips. A laptop on a low battery should still draw the picture.
            battery_percentage_stop_limit=0,
            stepwise_image_output_dir=None,
            # More than one seed keeps the transformer loaded between pictures.
            seed=[1, 2],
            prompt_file=None,
            verify=False,
            image_path=None,
            verify_retries=0,
            pid_decode=False,
            mlx_cache_limit_gb=1,
        ),
        model=flux,
        latent_creator=Flux2LatentCreator,
    )
    # mflux drops the text encoder after one picture unless this stays on.
    # Every later prompt would then fail.
    if saver is not None:
        saver.keep_text_encoder = True
    return flux


def _picture_seed(job: dict[str, object]) -> int:
    raw = job.get("seed")
    if isinstance(raw, int) and not isinstance(raw, bool) and 0 <= raw < 2**31:
        return raw
    return secrets.randbits(31)


def _draw(flux: object, prompt: str, seed: int) -> bytes:
    # The callback list seed=[1, 2] only keeps the model loaded. It is not this picture's noise.
    cached = getattr(flux, "prompt_cache", None)
    if isinstance(cached, dict):
        cached.clear()
    result = flux.generate_image(  # type: ignore[attr-defined]
        seed=seed,
        prompt=prompt,
        num_inference_steps=4,
        width=512,
        height=512,
        guidance=1.0,
    )
    picture = result.image
    buffer = io.BytesIO()
    picture.convert("RGB").save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def _reply(payload: dict[str, object]) -> None:
    print(json.dumps(payload), flush=True)


def main() -> None:
    if len(sys.argv) < 2:
        _reply({"error": "model id missing"})
        raise SystemExit(1)
    model_name = sys.argv[1]
    try:
        flux = _load(model_name)
    except ImportError:
        _reply({"error": "The local image extra is not installed"})
        raise SystemExit(1) from None
    except Exception as exc:
        _reply({"error": f"The local image model is not loaded: {exc}"})
        raise SystemExit(1) from None
    _reply({"ready": True})
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                job = json.loads(line)
                prompt = str(job["prompt"])
            except (json.JSONDecodeError, KeyError, TypeError):
                _reply({"error": "The image request could not be read"})
                continue
            try:
                data = _draw(flux, prompt, _picture_seed(job))
            except Exception as exc:
                _reply({"error": str(exc)})
                continue
            _reply({"jpeg_b64": base64.b64encode(data).decode()})
    finally:
        _clear_metal()


if __name__ == "__main__":
    main()
