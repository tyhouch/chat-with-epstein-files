"""
Session management utilities
"""
import uuid
from typing import Optional


def generate_session_id() -> str:
    """
    Generate a unique session ID.

    Returns:
        A unique session ID string
    """
    return str(uuid.uuid4())


def validate_session_id(session_id: Optional[str]) -> bool:
    """
    Validate a session ID format.

    Args:
        session_id: The session ID to validate

    Returns:
        True if valid, False otherwise
    """
    if not session_id:
        return False

    try:
        # Try to parse as UUID
        uuid.UUID(session_id)
        return True
    except (ValueError, AttributeError):
        return False
