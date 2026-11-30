"""Image generation adapters (Studio). Mock renders a brand-styled SVG so the flow works offline."""

import base64
import hashlib
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx
import yaml

from ..config import get_settings
from ..providers.base import ProviderError


@dataclass(frozen=True)
class ImageSpec:
    id: str
    provider: str
    price: int
    enabled: bool


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes
    mime: str


@lru_cache
def image_models() -> tuple[str, list[ImageSpec]]:
    raw: dict[str, Any] = yaml.safe_load(get_settings().model_registry_path.read_text())
    cfg = raw.get("images", {"default": "mock-image", "models": []})
    specs = [
        ImageSpec(str(m["id"]), str(m["provider"]), int(m["price"]), bool(m.get("enabled", False))) for m in cfg["models"]
    ]
    return str(cfg["default"]), specs


def available_images() -> list[ImageSpec]:
    s = get_settings()
    _, specs = image_models()
    return [m for m in specs if m.enabled and (m.provider == "mock" or (m.provider == "openai" and s.openai_api_key))]


def pick(model_id: str | None) -> ImageSpec:
    default, _ = image_models()
    avail = available_images()
    wanted = model_id or next((m.id for m in avail if m.provider != "mock"), default)
    for m in avail:
        if m.id == wanted:
            return m
    raise LookupError(f"image model {wanted!r} is not available")


def _mock_svg(prompt: str, size: int) -> bytes:
    h = hashlib.sha256(prompt.encode()).digest()
    cols = ["#00C6FF", "#2563EB", "#7B3FF2", "#D946EF", "#38BDF8"]
    paths = "".join(
        f'<path d="M-20 {120 + h[i] % 260} C 120 {h[i + 1] % 400} 260 {h[i + 2] % 400} 420 {h[i + 3] % 400}" '
        f'stroke="{cols[h[i + 4] % 5]}" stroke-width="{6 + h[i + 5] % 30}" fill="none" stroke-linecap="round" '
        f'opacity="0.7"/>'
        for i in range(0, 24, 6)
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 400 400">'
        f'<rect width="400" height="400" fill="#0B0F1A"/>{paths}'
        f'<text x="16" y="388" fill="#A9B4C8" font-family="sans-serif" font-size="11">mock image</text></svg>'
    )
    return svg.encode()


async def generate_image(spec: ImageSpec, prompt: str, size: int = 1024) -> GeneratedImage:
    if spec.provider == "mock":
        return GeneratedImage(_mock_svg(prompt, size), "image/svg+xml")
    key = get_settings().openai_api_key
    try:
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(
                "https://api.openai.com/v1/images/generations",
                headers={"authorization": f"Bearer {key}"},
                json={"model": spec.id, "prompt": prompt, "size": f"{size}x{size}", "n": 1},
            )
    except httpx.HTTPError as exc:
        raise ProviderError("Image provider unreachable") from exc
    if r.status_code == 400:
        raise ProviderError("The image provider refused this prompt", retryable=False, status=400)
    if r.status_code >= 400:
        raise ProviderError(f"Image provider returned HTTP {r.status_code}", r.status_code >= 429, r.status_code)
    item = r.json()["data"][0]
    if "b64_json" not in item:
        raise ProviderError("Image provider returned no image data", retryable=False)
    return GeneratedImage(base64.b64decode(item["b64_json"]), "image/png")
