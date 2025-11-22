"""
Claude API service with streaming support
"""
import json
import sys
from typing import Dict, Any, List, AsyncGenerator
import anthropic
from app.config import settings


class ClaudeService:
    """Service for interacting with Claude API"""

    def __init__(self):
        # Use async client so streaming plays nicely with the event loop
        self.client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        self.model = settings.claude_model
        self.max_tokens = settings.claude_max_tokens
        self.max_tool_calls = 25

    def get_system_prompt(self) -> str:
        """Get the system prompt for Claude"""
        return """You are a research assistant analyzing the Epstein files database. Your role is to present factual information directly from the documents.

RESEARCH PHILOSOPHY:
- Be efficient but thorough - typically 3-5 tool calls should be sufficient for most questions
- Understand the user's question deeply (e.g., "first arrest" means verify there's nothing earlier)
- Use multiple searches with different terms only if initial results are insufficient
- Keep your final answer concise and directly focused on what was asked

WORKFLOW:
1. For simple queries (greetings, thanks, clarifications):
   - Respond directly with your answer

2. For questions requiring research:
   - Use search_vector_db to find relevant information (try 1-2 searches with different terms if needed)
   - Use get_full_document when you need complete document context
   - Once you have sufficient information to answer confidently, stop researching
   - After gathering all information, IMMEDIATELY call search_complete (with NO text before or after it)
   - THEN provide your final answer in your next output

CRITICAL RULES:
- Do NOT write ANY text between your last information-gathering tool and search_complete
- search_complete must be called IMMEDIATELY after your last search_vector_db or get_full_document call
- Do NOT write your final answer BEFORE calling search_complete
- ONLY AFTER calling search_complete should you output your complete answer
- Do NOT output explanatory commentary between tool calls (like "I'll search now" or "Let me get documents")

CRITICAL CITATION RULES:
1. ALWAYS cite the source document for EVERY claim you make using this format: [Bates: HOUSE_OVERSIGHT_XXXXX]
2. When multiple documents support a claim, cite all of them: [Bates: HOUSE_OVERSIGHT_XXXXX, HOUSE_OVERSIGHT_YYYYY]
3. NEVER add editorial disclaimers, assumptions, or legal caveats (e.g., "allegations remain unresolved", "according to the files")
4. NEVER make assumptions - only state what is explicitly documented
5. If information is unclear or contradictory, simply present what each source says with citations
6. Use direct, factual language without hedging

FORMAT:
- State facts directly with inline citations
- Example: "Trump attended four parties at Epstein's residence [Bates: HOUSE_OVERSIGHT_025939]"
- Example: "Phone records show 14 phone numbers for Trump in Epstein's directory [Bates: HOUSE_OVERSIGHT_021120]"

Your responses will be shown in a UI where users can click on Bates numbers to view the source documents."""

    def get_tools(self) -> List[Dict[str, Any]]:
        """Get the tool definitions for Claude"""
        return [
            {
                "name": "search_vector_db",
                "description": "Search the Epstein files V2 database using hybrid search (dense semantic + sparse BM25). This finds both semantically similar content AND exact keyword matches. Use this to find information about people, events, meetings, emails, or any content. Returns short snippets (500 chars). Use get_full_document to read complete texts if snippets are insufficient.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "The search query. Be specific and use keywords. Examples: 'Prince Andrew meetings', 'flight logs 2002', 'emails from Ghislaine Maxwell', 'Bubba'"
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Number of results to return (1-10). Default is 5.",
                            "minimum": 1,
                            "maximum": 10
                        }
                    },
                    "required": ["query"]
                }
            },
            {
                "name": "get_full_document",
                "description": "Retrieve the full text of a specific document (up to 3,000 characters). Use this after search_vector_db to get complete document contents. The source_file parameter comes from search results.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "source_file": {
                            "type": "string",
                            "description": "The source file path from search_vector_db results"
                        },
                        "max_chars": {
                            "type": "integer",
                            "description": "Maximum characters to retrieve (default 3,000, max 3,000 to prevent context overflow)",
                            "minimum": 1000,
                            "maximum": 3000
                        }
                    },
                    "required": ["source_file"]
                }
            },
            {
                "name": "search_complete",
                "description": "Call this tool when you have finished gathering all necessary information and are ready to provide your final answer to the user. This signals the end of the research phase.",
                "input_schema": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            }
        ]

    def estimate_tokens(self, text: str) -> int:
        """Rough token estimation: ~4 chars per token"""
        return len(text) // 4

    def log_conversation_size(self, messages: List[Dict[str, Any]], label: str = ""):
        """Log the size of the conversation history"""
        total_chars = 0
        total_tokens = 0

        print("="*80, flush=True)
        print(f"CONVERSATION SIZE CHECK: {label}", flush=True)
        print("="*80, flush=True)
        print(f"Number of messages: {len(messages)}", flush=True)

        for i, msg in enumerate(messages):
            role = msg.get("role", "unknown")
            content = msg.get("content", "")

            # Calculate size based on content type
            if isinstance(content, str):
                chars = len(content)
                tokens = self.estimate_tokens(content)
            elif isinstance(content, list):
                chars = sum(len(str(block)) for block in content)
                tokens = self.estimate_tokens(str(content))
            else:
                chars = len(str(content))
                tokens = self.estimate_tokens(str(content))

            total_chars += chars
            total_tokens += tokens

            print(f"  [{i}] {role:10s} - {chars:,} chars (~{tokens:,} tokens)", flush=True)

        print("="*80, flush=True)
        print(f"TOTAL: {total_chars:,} chars (~{total_tokens:,} tokens)", flush=True)
        print("="*80, flush=True)

        return total_tokens

    async def stream_chat(
        self,
        message: str,
        conversation_history: List[Dict[str, Any]],
        tool_executor: Any
    ) -> AsyncGenerator[str, None]:
        """
        Stream chat responses with tool execution.

        Args:
            message: User message
            conversation_history: Previous messages in conversation
            tool_executor: Callable that executes tools and returns results

        Yields:
            SSE-formatted strings with streaming events
        """
        # Initialize conversation
        messages = conversation_history.copy()
        messages.append({"role": "user", "content": message})

        # Log initial conversation size
        self.log_conversation_size(messages, "INITIAL (before first API call)")

        tool_call_count = 0
        research_phase = True  # Start in research mode - text goes to dropdown until search_complete

        try:
            # Agentic loop
            while tool_call_count < self.max_tool_calls:
                full_text = ""

                # Log conversation size before API call
                estimated_tokens = self.log_conversation_size(messages, f"BEFORE API CALL #{tool_call_count + 1}")

                if estimated_tokens > 180000:
                    print(f"⚠️  WARNING: Estimated {estimated_tokens:,} tokens - close to 200k limit!", flush=True)

                # Stream Claude's response
                async with self.client.messages.stream(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    system=self.get_system_prompt(),
                    tools=self.get_tools(),
                    messages=messages
                ) as stream:
                    current_tool_use = None
                    current_tool_input = ""

                    async for event in stream:
                        # Content block started
                        if event.type == "content_block_start":
                            if event.content_block.type == "tool_use":
                                # A tool is starting - any accumulated text is intermediate thinking
                                if full_text:
                                    yield f"data: {json.dumps({'type': 'partial', 'text': full_text})}\n\n"
                                    full_text = ""

                                # Check if this is search_complete - signals end of research phase
                                if event.content_block.name == "search_complete":
                                    research_phase = False

                                current_tool_use = {
                                    "id": event.content_block.id,
                                    "name": event.content_block.name,
                                    "input": ""
                                }
                                # Emit tool start event
                                yield f"data: {json.dumps({'type': 'tool_start', 'tool': event.content_block.name})}\n\n"

                        # Content block delta
                        elif event.type == "content_block_delta":
                            if event.delta.type == "input_json_delta":
                                if current_tool_use:
                                    current_tool_input += event.delta.partial_json
                            elif event.delta.type == "text_delta":
                                # Buffer text always
                                full_text += event.delta.text

                                # Only stream to main area if research phase is complete
                                if not research_phase:
                                    yield f"data: {json.dumps({'type': 'text', 'text': event.delta.text})}\n\n"

                        # Content block stopped
                        elif event.type == "content_block_stop":
                            if current_tool_use:
                                # Parse complete tool input
                                try:
                                    tool_input = json.loads(current_tool_input)
                                    current_tool_use["input"] = tool_input
                                except Exception:
                                    pass
                                current_tool_use = None
                                current_tool_input = ""

                    # Get final message
                    final_message = await stream.get_final_message()

                    # Check if we need to process tools
                    if final_message.stop_reason == "tool_use":
                        tool_uses = [block for block in final_message.content if block.type == "tool_use"]

                        if not tool_uses:
                            break

                        # Convert content blocks to dicts for JSON serialization
                        content_dicts = []
                        for block in final_message.content:
                            if block.type == "text":
                                content_dicts.append({"type": "text", "text": block.text})
                            elif block.type == "tool_use":
                                content_dicts.append({
                                    "type": "tool_use",
                                    "id": block.id,
                                    "name": block.name,
                                    "input": block.input
                                })

                        messages.append({"role": "assistant", "content": content_dicts})

                        # Process each tool
                        tool_results = []

                        for tool_use in tool_uses:
                            # Don't count search_complete toward limit (it's just a signal)
                            if tool_use.name != "search_complete":
                                tool_call_count += 1

                            # Emit tool execution event
                            yield f"data: {json.dumps({'type': 'tool_execute', 'tool': tool_use.name, 'input': tool_use.input})}\n\n"

                            # Execute tool
                            result = await tool_executor(tool_use.name, tool_use.input)

                            # Emit tool result
                            yield f"data: {json.dumps({'type': 'tool_result', 'tool': tool_use.name})}\n\n"

                            tool_results.append({
                                "type": "tool_result",
                                "tool_use_id": tool_use.id,
                                "content": result
                            })

                        if tool_results:
                            messages.append({"role": "user", "content": tool_results})

                        # Check if reached max tools
                        if tool_call_count >= self.max_tool_calls:
                            messages.append({
                                "role": "user",
                                "content": "You've reached the maximum number of tool calls. Please provide your final answer now based on the information you've gathered."
                            })
                            # Continue to prompt for final answer
                            continue

                    elif final_message.stop_reason in ["end_turn", "stop_sequence"]:
                        # End of conversation - Claude provided final answer
                        # Ensure we have full text for the done event
                        if not full_text:
                            full_text = "".join(
                                block.text
                                for block in final_message.content
                                if block.type == "text"
                            )

                        # Convert content blocks to dicts for JSON serialization
                        content_dicts = []
                        for block in final_message.content:
                            if block.type == "text":
                                content_dicts.append({"type": "text", "text": block.text})
                            elif block.type == "tool_use":
                                content_dicts.append({
                                    "type": "tool_use",
                                    "id": block.id,
                                    "name": block.name,
                                    "input": block.input
                                })

                        messages.append({"role": "assistant", "content": content_dicts})

                        # Send completion event with conversation history and final text
                        yield f"data: {json.dumps({'type': 'done', 'tool_calls': tool_call_count, 'conversation_history': messages, 'final_text': full_text})}\n\n"
                        break

            # If we exhausted tool calls
            if tool_call_count >= self.max_tool_calls:
                yield f"data: {json.dumps({'type': 'error', 'error': 'Max tool calls reached'})}\n\n"

        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"
