"""
Pydantic models for document endpoints
"""
from typing import Optional
from pydantic import BaseModel, Field


class DocumentRequest(BaseModel):
    """Request model for document retrieval"""
    bates_number: str = Field(..., description="Bates number of the document to retrieve")


class DocumentResponse(BaseModel):
    """Response model for document retrieval"""
    bates_number: str = Field(..., description="Bates number of the document")
    content: str = Field(..., description="Full text content of the document")
    source_file: str = Field(..., description="Path to the source file")
    source_type: str = Field(..., description="Type of source (ocr or text)")
    image_base64: Optional[str] = Field(None, description="Base64 encoded image if available")
    has_image: bool = Field(default=False, description="Whether the document has an associated image")
