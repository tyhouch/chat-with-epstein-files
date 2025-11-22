"""
Debug endpoints to validate streaming behavior.
"""
import asyncio
from fastapi import APIRouter
from fastapi.responses import StreamingResponse

router = APIRouter()


async def _counter_stream():
    # Emit 5 chunks with small delays so clients can verify streaming.
    for i in range(5):
        yield f"data: {{\"tick\": {i}}}\n\n"
        await asyncio.sleep(0.2)


@router.get("/debug/stream")
async def debug_stream():
    """Simple streaming endpoint to verify chunked delivery."""
    return StreamingResponse(
        _counter_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
