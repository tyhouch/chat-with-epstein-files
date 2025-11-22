"""
FastAPI main application for Epstein Files RAG Backend
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from qdrant_client import QdrantClient

from app.config import settings
from app.services.search import DenseEmbedder, BM25SparseVectorizer, HybridSearcher
from app.services.claude import ClaudeService
from app.api import health, document, chat, debug

# Initialize FastAPI
app = FastAPI(
    title="Epstein Files RAG Backend",
    description="Backend API for searching and chatting with the Epstein Files database",
    version="1.0.0"
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Qdrant client
print("Initializing Qdrant client...")
qdrant_client = QdrantClient(url=settings.qdrant_url, timeout=60)
print("Qdrant client initialized")

# Initialize hybrid searcher
print("Initializing hybrid searcher...")
dense_embedder = DenseEmbedder(
    api_key=settings.openai_api_key,
    model=settings.embedding_model
)
bm25_vectorizer = BM25SparseVectorizer()
hybrid_searcher = HybridSearcher(
    qdrant_client,
    settings.qdrant_collection,
    dense_embedder,
    bm25_vectorizer
)
print("Hybrid searcher ready")

# Initialize Claude service
print("Initializing Claude service...")
claude_service = ClaudeService()
print("Claude service ready")

# Register routers
app.include_router(health.router, tags=["Health"])
app.include_router(document.router, tags=["Documents"])
app.include_router(chat.router, tags=["Chat"])
app.include_router(debug.router, tags=["Debug"])


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Epstein Files RAG Backend",
        "version": "1.0.0",
        "docs": "/docs"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=True
    )
