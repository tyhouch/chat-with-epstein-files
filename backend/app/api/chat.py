"""
Chat streaming endpoint with tool execution
"""
import json
import time
from typing import Dict, Any
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from app.models.chat import ChatRequest
from app.services.claude import ClaudeService
from app.services.search import HybridSearcher
from app.services.storage import storage_service
from app.services.rate_limiter import session_store

router = APIRouter()


async def get_hybrid_searcher():
    """Dependency to get hybrid searcher instance"""
    # This will be injected by the main app
    from main import hybrid_searcher
    return hybrid_searcher


async def get_claude_service():
    """Dependency to get Claude service instance"""
    # This will be injected by the main app
    from main import claude_service
    return claude_service


def search_vector_db(query: str, limit: int, searcher: HybridSearcher) -> Dict[str, Any]:
    """
    Hybrid search using dense + sparse vectors with RRF fusion.

    Args:
        query: Search query
        limit: Number of results to return
        searcher: HybridSearcher instance

    Returns:
        Dictionary with search results
    """
    start_time = time.time()
    print(f"Searching for: '{query}'")

    try:
        print(f"  -> Calling hybrid_searcher.search with limit={limit}")
        search_start = time.time()
        results = searcher.search(query, limit=limit)
        search_time = time.time() - search_start
        print(f"  ✓ Search completed in {search_time:.3f}s - Got {len(results)} results")

        formatted_results = []
        bates_to_prefetch = []

        for result in results:
            text_snippet = result['text'][:500]
            bates_number = result['bates_number']

            formatted_results.append({
                "rank": len(formatted_results) + 1,
                "score": result['score'],
                "bates_number": bates_number,
                "source_type": result['source_type'],
                "source_file": result['source_file'],
                "text": text_snippet,
                "chunk_info": f"{result['chunk_index'] + 1}/{result['total_chunks']}"
            })

            # Collect top 3 unique Bates numbers for prefetching
            if len(bates_to_prefetch) < 3 and bates_number not in bates_to_prefetch:
                bates_to_prefetch.append(bates_number)

        # Prefetch top documents in background
        if bates_to_prefetch:
            prefetch_start = time.time()
            print(f"  -> Prefetching {len(bates_to_prefetch)} documents in background")
            documents_to_prefetch = []
            for bates in bates_to_prefetch:
                # Find the full result for this Bates number
                full_result = next((r for r in results if r['bates_number'] == bates), None)
                if full_result:
                    documents_to_prefetch.append((
                        bates,
                        full_result['source_type'],
                        full_result['source_file']
                    ))
            storage_service.prefetch_documents_async(documents_to_prefetch)
            prefetch_time = time.time() - prefetch_start
            print(f"  ✓ Prefetch initiated in {prefetch_time:.3f}s")

        total_time = time.time() - start_time
        print(f"  ✓ Total search_vector_db time: {total_time:.3f}s")

        return {
            "results": formatted_results,
            "total_found": len(results),
            "returned": len(formatted_results),
            "message": f"Found {len(formatted_results)} results using hybrid search."
        }
    except Exception as e:
        import traceback
        print(f"  Search failed: {e}")
        print(f"  Traceback:\n{traceback.format_exc()}")
        return {
            "results": [],
            "total_found": 0,
            "returned": 0,
            "error": str(e),
            "message": f"Search failed: {e}"
        }


def get_full_document(source_file: str, max_chars: int = 3000) -> Dict[str, Any]:
    """
    Retrieve the full text of a specific document.

    Args:
        source_file: Path to source file
        max_chars: Maximum characters to retrieve (default 5000 to prevent context overflow)

    Returns:
        Dictionary with document content
    """
    start_time = time.time()
    print(f"  -> Fetching full document: {source_file} (max {max_chars} chars)")
    result = storage_service.get_full_document(source_file, max_chars)
    elapsed = time.time() - start_time

    if result.get('cached'):
        print(f"  ✓ Document retrieved from cache in {elapsed:.3f}s (instant!) - {result.get('char_count', 0):,} chars")
    else:
        print(f"  ✓ Document retrieved from GCS in {elapsed:.3f}s - {result.get('char_count', 0):,} chars")

    return result


@router.post("/api/chat/stream")
async def chat_stream(
    request: ChatRequest,
    searcher: HybridSearcher = Depends(get_hybrid_searcher),
    claude: ClaudeService = Depends(get_claude_service)
):
    """
    Stream chat responses with visible tool calls.

    Args:
        request: Chat request with message and conversation history
        searcher: Hybrid searcher instance
        claude: Claude service instance

    Returns:
        StreamingResponse with SSE events
    """
    # Check rate limit
    session_store.check_and_increment(request.session_id)

    # Tool executor function
    async def execute_tool(tool_name: str, tool_input: Dict[str, Any]) -> str:
        """Execute a tool call and return results as JSON string."""
        if tool_name == "search_vector_db":
            query = tool_input.get("query", "")
            limit = tool_input.get("limit", 5)
            response = search_vector_db(query, limit, searcher)
            return json.dumps(response, indent=2)

        elif tool_name == "get_full_document":
            source_file = tool_input.get("source_file", "")
            max_chars = tool_input.get("max_chars", 3000)
            result = get_full_document(source_file, max_chars)

            # Remove image_base64 from tool result to prevent context overflow
            # (images can be 2+ million chars when base64 encoded)
            result_for_claude = result.copy()
            result_for_claude.pop('image_base64', None)

            return json.dumps(result_for_claude, indent=2)

        elif tool_name == "search_complete":
            # Signal that research phase is complete - just return success
            return json.dumps({"status": "Research complete, ready for final answer"})

        return json.dumps({"error": f"Unknown tool: {tool_name}"})

    # Stream the chat response
    return StreamingResponse(
        claude.stream_chat(
            request.message,
            request.conversation_history,
            execute_tool
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        }
    )
