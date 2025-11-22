"""
Health check endpoint
"""
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class HealthResponse(BaseModel):
    """Health check response"""
    status: str
    version: str


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """
    Health check endpoint to verify the API is running.

    Returns:
        HealthResponse with status and version
    """
    return HealthResponse(status="ok", version="1.0.0")
