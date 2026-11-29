from __future__ import annotations

import json
import time
from typing import Any, AsyncIterator
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.api.auth import require_user_api_key
from backend.catalog.models import estimate_prompt_tokens, get_model, list_models
from backend.coordinator.engine import Coordinator
from shared.protocol import ChatMessage


router = APIRouter(prefix="/v1", tags=["openai"], dependencies=[Depends(require_user_api_key)])


class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[ChatMessage] = Field(min_length=1)
    max_tokens: int = Field(default=256, ge=1, le=8192)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    stream: bool = False


@router.get("/models")
async def openai_list_models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [
            {
                "id": m.id,
                "object": "model",
                "owned_by": "p2p-compute-phase1",
                "display_name": m.display_name,
                "max_context_tokens": m.max_context_tokens,
                "min_vram_mb": m.min_vram_mb,
                "min_ram_mb": m.min_ram_mb,
                "quantization": m.quantization,
                "tasks": list(m.tasks),
                "price_per_1m_usd": m.price_per_1m_usd,
            }
            for m in list_models()
        ],
    }


@router.post("/chat/completions")
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
) -> Any:
    model_spec = get_model(body.model)
    if model_spec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{body.model}' is not in the Phase 1 catalog",
        )

    prompt_tokens_est = estimate_prompt_tokens(body.messages)
    if prompt_tokens_est + body.max_tokens > model_spec.max_context_tokens:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Prompt ({prompt_tokens_est} est. tokens) + max_tokens ({body.max_tokens}) "
                f"exceeds context limit ({model_spec.max_context_tokens}) for {model_spec.id}"
            ),
        )

    coordinator: Coordinator = request.app.state.coordinator
    job = await coordinator.submit_job(
        model_spec=model_spec,
        messages=body.messages,
        max_tokens=body.max_tokens,
        temperature=body.temperature,
        stream=body.stream,
    )

    created_ts = int(time.time())
    completion_id = f"chatcmpl-{uuid4().hex[:16]}"

    if not body.stream:
        try:
            content, comp = await coordinator.wait_for_completion(job)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Inference failed: {exc}",
            ) from exc

        total_completion_tokens = max(comp.completion_tokens, job.emitted_tokens)
        return {
            "id": completion_id,
            "object": "chat.completion",
            "created": created_ts,
            "model": model_spec.id,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": comp.prompt_tokens,
                "completion_tokens": total_completion_tokens,
                "total_tokens": comp.prompt_tokens + total_completion_tokens,
            },
            "p2p_meta": {
                "job_id": job.job_id,
                "provider_id": job.served_provider_id,
                "provider_name": job.served_provider_name,
                "attempts": job.attempts,
                "retries": job.retries,
                "ttft_ms": comp.ttft_ms,
                "tokens_per_sec": comp.tokens_per_sec,
            },
        }

    async def sse_generator() -> AsyncIterator[str]:
        async for ev in coordinator.stream_events(job):
            if ev.kind == "token":
                chunk = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": model_spec.id,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": ev.token},
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(chunk)}\n\n"
            elif ev.kind == "done" and ev.completion is not None:
                total_completion_tokens = max(ev.completion.completion_tokens, job.emitted_tokens)
                final_chunk = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": model_spec.id,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": ev.completion.prompt_tokens,
                        "completion_tokens": total_completion_tokens,
                        "total_tokens": ev.completion.prompt_tokens + total_completion_tokens,
                    },
                    "p2p_meta": {
                        "job_id": job.job_id,
                        "provider_id": job.served_provider_id,
                        "provider_name": job.served_provider_name,
                        "attempts": job.attempts,
                        "retries": job.retries,
                        "ttft_ms": ev.completion.ttft_ms,
                        "tokens_per_sec": ev.completion.tokens_per_sec,
                    },
                }
                yield f"data: {json.dumps(final_chunk)}\n\n"
                yield "data: [DONE]\n\n"
            elif ev.kind == "error":
                err_chunk = {"error": {"message": ev.error, "type": "provider_failover_exhausted"}}
                yield f"data: {json.dumps(err_chunk)}\n\n"
                yield "data: [DONE]\n\n"

    return StreamingResponse(sse_generator(), media_type="text/event-stream")
