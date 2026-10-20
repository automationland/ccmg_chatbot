"""API routes for chat and RAG operations."""
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas.chat import ChatRequest, ChatResponse
from app.agents.legal_agent import LegalAgent, get_legal_agent
from app.core.exceptions import ChatError
from app.core.logger import logger

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    agent: LegalAgent = Depends(get_legal_agent),
) -> ChatResponse:
    """Chat endpoint using LegalAgent with persistent session history."""
    try:
        logger.info(f"Received chat request: {request.query} [Session: {request.session_id}]")

        result = await agent.process_message(request)

        return ChatResponse(**result)
    except ChatError as e:
        logger.warning(f"Chat request failed safely: {e}")
        raise HTTPException(status_code=e.status_code, detail=e.user_message)
    except Exception as e:
        logger.error(f"Error in chat endpoint: {e}")
        raise HTTPException(status_code=500, detail="Chat service is temporarily unavailable.")


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    agent: LegalAgent = Depends(get_legal_agent),
) -> StreamingResponse:
    """
    Server-Sent Events version of POST /chat/.

    Events: `status` {"stage": "searching" | "generating"}, `token` {"text"} while the answer is written,
    then `done` (same body as POST /chat/ — its `answer` replaces the streamed text), or `error` {"detail"}.
    """
    logger.info(f"Received chat stream request: {request.query} [Session: {request.session_id}]")

    async def events():
        try:
            async for event, data in agent.process_message_stream(request):
                yield _sse(event, ChatResponse(**data).model_dump() if event == "done" else data)
        except ChatError as e:
            logger.warning(f"Chat stream failed safely: {e}")
            yield _sse("error", {"detail": e.user_message, "status_code": e.status_code})
        except Exception as e:
            logger.error(f"Error in chat stream endpoint: {e}")
            yield _sse("error", {"detail": "Chat service is temporarily unavailable.", "status_code": 500})

    # X-Accel-Buffering: nginx must not buffer, or the client gets everything at the end
    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
