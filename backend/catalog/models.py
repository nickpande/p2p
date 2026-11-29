from __future__ import annotations

from dataclasses import dataclass

from shared.protocol import CapacityLimits, ChatMessage, HardwareSpec


@dataclass(frozen=True)
class ModelSpec:
    id: str
    display_name: str
    min_vram_mb: int
    min_ram_mb: int
    max_context_tokens: int
    quantization: str
    tasks: tuple[str, ...]
    sha256_checksum: str
    ollama_tag: str
    tier: str
    price_per_1m_usd: float


PHASE1_MODELS: dict[str, ModelSpec] = {
    "llama-3.2-3b-instruct-q4": ModelSpec(
        id="llama-3.2-3b-instruct-q4",
        display_name="Llama 3.2 3B Instruct (Q4_K_M)",
        min_vram_mb=0,  # Can run on CPU-only or modest GPU
        min_ram_mb=2048,
        max_context_tokens=8192,
        quantization="Q4_K_M",
        tasks=("chat", "summarizing", "basic-qa"),
        sha256_checksum="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        ollama_tag="llama3.2:3b-instruct-q4_K_M",
        tier="small",
        price_per_1m_usd=0.06,
    ),
    "qwen2.5-7b-instruct-q4": ModelSpec(
        id="qwen2.5-7b-instruct-q4",
        display_name="Qwen 2.5 7B Instruct (Q4_K_M)",
        min_vram_mb=5120,
        min_ram_mb=6144,
        max_context_tokens=8192,
        quantization="Q4_K_M",
        tasks=("chat", "summarizing", "coding", "translation"),
        sha256_checksum="9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        ollama_tag="qwen2.5:7b-instruct-q4_K_M",
        tier="medium",
        price_per_1m_usd=0.09,
    ),
}


def get_model(model_id: str) -> ModelSpec | None:
    return PHASE1_MODELS.get(model_id)


def list_models() -> list[ModelSpec]:
    return list(PHASE1_MODELS.values())


def estimate_prompt_tokens(messages: list[ChatMessage]) -> int:
    # Conservative ~4 chars/token approximation plus per-message framing overhead
    total_chars = sum(len(m.content) + len(m.role) + 8 for m in messages)
    return max(1, (total_chars + 3) // 4)


def provider_fits_model(
    model: ModelSpec,
    hardware: HardwareSpec,
    limits: CapacityLimits,
    ram_free_mb: int | None = None,
    vram_free_mb: int | None = None,
) -> bool:
    """Check whether a Provider's hardware and fixed capacity caps can run the model."""
    effective_ram = min(limits.ram_mb, ram_free_mb if ram_free_mb is not None else hardware.ram_free_mb)
    if effective_ram < model.min_ram_mb:
        return False

    if model.min_vram_mb > 0:
        effective_vram = min(
            limits.vram_mb,
            vram_free_mb if vram_free_mb is not None else hardware.vram_free_mb,
        )
        if limits.gpu_pct <= 0 or effective_vram < model.min_vram_mb:
            return False

    return True
