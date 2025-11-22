"""
Configuration for Epstein Files RAG Backend
"""
import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings

load_dotenv()


class Settings(BaseSettings):
    """Application settings"""

    # API Keys
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", "")  # Keep for backwards compatibility

    # Qdrant
    qdrant_url: str = os.getenv("QDRANT_URL", "http://34.42.77.18:6333")
    qdrant_collection: str = os.getenv("QDRANT_COLLECTION", "epstein_files_v2")

    # GCP Storage
    gcp_bucket_name: str = os.getenv("GCP_BUCKET_NAME", "epstein-files-govai")

    # Embedding
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    embedding_dimensions: int = 1536

    # Claude
    claude_model: str = "claude-haiku-4-5"
    claude_max_tokens: int = 4096

    # Rate Limiting
    max_messages_per_session: int = 10
    session_ttl_seconds: int = 3600  # 1 hour

    # CORS
    cors_origins: list = [
        "http://localhost:3000",   # Local dev (original)
        "http://localhost:42069",  # Local dev (new port)
        "https://ai-gov.us",       # Production domain
        "https://www.ai-gov.us",   # Production domain (www)
        "https://epstein-files-chat.vercel.app",
        "https://epstein-files-chat-thunderbird-labs.vercel.app",
        "https://epstein-files-chat-tyhouch-thunderbird-labs.vercel.app",
    ]

    # Server
    port: int = int(os.getenv("PORT", "8080"))

    # Paths (for local development/testing)
    # When deployed, set BASE_DIR to empty string to force GCS usage
    base_dir: str = os.getenv("BASE_DIR", "/Users/tylerhouchin/code/pproj/ai-gov/chat-with-epstein-files")

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
