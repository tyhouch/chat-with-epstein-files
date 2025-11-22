"""
Rate limiting service for chat sessions
"""
import time
from typing import Dict, Any
from fastapi import HTTPException
from app.config import settings


class SessionStore:
    """In-memory session store for rate limiting"""

    def __init__(self):
        self.sessions: Dict[str, Dict[str, Any]] = {}
        self.max_messages = settings.max_messages_per_session
        self.ttl_seconds = settings.session_ttl_seconds

    def check_and_increment(self, session_id: str) -> None:
        """
        Check rate limit and increment message count for a session.

        Args:
            session_id: The session ID

        Raises:
            HTTPException: If rate limit is exceeded
        """
        current_time = time.time()

        # Clean up expired sessions
        self._cleanup_expired_sessions(current_time)

        # Get or create session
        if session_id not in self.sessions:
            self.sessions[session_id] = {
                "message_count": 0,
                "created_at": current_time,
                "last_message_at": current_time
            }

        session = self.sessions[session_id]

        # Check if session is expired
        if current_time - session["created_at"] > self.ttl_seconds:
            # Reset session
            self.sessions[session_id] = {
                "message_count": 0,
                "created_at": current_time,
                "last_message_at": current_time
            }
            session = self.sessions[session_id]

        # Check rate limit
        if session["message_count"] >= self.max_messages:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded. Maximum {self.max_messages} messages per session. Please start a new session."
            )

        # Increment count
        session["message_count"] += 1
        session["last_message_at"] = current_time

    def _cleanup_expired_sessions(self, current_time: float) -> None:
        """
        Remove expired sessions from the store.

        Args:
            current_time: Current timestamp
        """
        expired_sessions = [
            session_id
            for session_id, session in self.sessions.items()
            if current_time - session["created_at"] > self.ttl_seconds
        ]

        for session_id in expired_sessions:
            del self.sessions[session_id]

    def get_session_info(self, session_id: str) -> Dict[str, Any]:
        """
        Get information about a session.

        Args:
            session_id: The session ID

        Returns:
            Dictionary with session information
        """
        if session_id not in self.sessions:
            return {
                "session_id": session_id,
                "message_count": 0,
                "remaining_messages": self.max_messages,
                "exists": False
            }

        session = self.sessions[session_id]
        current_time = time.time()

        # Check if expired
        if current_time - session["created_at"] > self.ttl_seconds:
            return {
                "session_id": session_id,
                "message_count": 0,
                "remaining_messages": self.max_messages,
                "exists": False,
                "expired": True
            }

        return {
            "session_id": session_id,
            "message_count": session["message_count"],
            "remaining_messages": self.max_messages - session["message_count"],
            "created_at": session["created_at"],
            "last_message_at": session["last_message_at"],
            "exists": True
        }

    def reset_session(self, session_id: str) -> None:
        """
        Reset a session's message count.

        Args:
            session_id: The session ID
        """
        if session_id in self.sessions:
            del self.sessions[session_id]


# Global session store instance
session_store = SessionStore()
