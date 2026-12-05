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
    download_url: str = ""
    file_size_mb: int = 0


PHASE1_MODELS: dict[str, ModelSpec] = {
    "llama-3.2-3b-instruct-q4": ModelSpec(
        id="llama-3.2-3b-instruct-q4",
        display_name="Llama 3.2 3B Instruct (Q4_K_M)",
        min_vram_mb=0,  # Can run on CPU-only or modest GPU
        min_ram_mb=2048,
        max_context_tokens=8192,
        quantization="Q4_K_M",
        tasks=("chat", "summarizing", "basic-qa"),
        sha256_checksum="",  # Computed on first download (trust-on-first-use)
        ollama_tag="llama3.2:3b-instruct-q4_K_M",
        tier="small",
        price_per_1m_usd=0.06,
        download_url="https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        file_size_mb=2020,
    ),
    "qwen2.5-7b-instruct-q4": ModelSpec(
        id="qwen2.5-7b-instruct-q4",
        display_name="Qwen 2.5 7B Instruct (Q4_K_M)",
        min_vram_mb=5120,
        min_ram_mb=6144,
        max_context_tokens=8192,
        quantization="Q4_K_M",
        tasks=("chat", "summarizing", "coding", "translation"),
        sha256_checksum="",  # Computed on first download (trust-on-first-use)
        ollama_tag="qwen2.5:7b-instruct-q4_K_M",
        tier="medium",
        price_per_1m_usd=0.09,
        download_url="https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/resolve/main/qwen2.5-7b-instruct-q4_k_m.gguf",
        file_size_mb=4680,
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
