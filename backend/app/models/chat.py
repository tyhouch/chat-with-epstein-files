"""
Pydantic models for chat endpoints
"""
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """A single chat message"""
    role: str = Field(..., description="Message role: 'user' or 'assistant'")
    content: str | List[Dict[str, Any]] = Field(..., description="Message content")


class ChatRequest(BaseModel):
    """Request model for chat endpoint"""
    message: str = Field(..., description="User message")
    session_id: str = Field(..., description="Session ID for rate limiting")
    conversation_history: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Previous messages in conversation"
    )


class ToolCall(BaseModel):
    """A tool call made by the assistant"""
    name: str
    input: Dict[str, Any]


class ChatResponse(BaseModel):
    """Response model for chat endpoint (non-streaming)"""
    answer: str
    conversation_history: List[Dict[str, Any]]
    tool_calls: int
