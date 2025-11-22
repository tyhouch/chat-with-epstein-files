"""
Configuration for Epstein Files V2 RAG System
"""
import os
from dotenv import load_dotenv

load_dotenv()

# API Keys
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")  # Keep for backwards compatibility
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

# Qdrant
QDRANT_URL = os.getenv("QDRANT_URL", "http://34.42.77.18:6333")
COLLECTION_NAME = "epstein_files_v2"

# Paths
BASE_DIR = "/Users/tylerhouchin/code/pproj/ai-gov/chat-with-epstein-files"
TEXT_DIR = f"{BASE_DIR}/extracted_data/Epstein Estate Documents - Seventh Production/TEXT"
IMAGES_DIR = f"{BASE_DIR}/images_extracted"
CACHE_DIR = f"{BASE_DIR}/embeddingv2/embeddings_cache_v2"

# Embedding
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536

# Chunking (universal for all files)
CHUNK_SIZE = 2048
CHUNK_OVERLAP = 400  # 20% overlap for better context preservation

# Upload
BATCH_SIZE = 100  # Number of points to upload to Qdrant at once
CHUNK_BATCH_SIZE = 100  # Number of chunks to embed at once (across multiple files)
CONCURRENT_WORKERS = 3  # Number of concurrent embedding API calls (reduced to avoid rate limits)
RESUME_ENABLED = True

# Test mode
TEST_MODE_FILE_LIMIT = 100  # Process only 100 files in test mode
