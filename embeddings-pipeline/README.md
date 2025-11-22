# Embeddings & Vector Database Pipeline

This directory contains the pipeline for converting preprocessed documents into searchable vectors and uploading them to Qdrant.

## Overview

The embeddings pipeline processes ~26,000 documents (text files + OCR markdown) into a hybrid vector database using both dense semantic embeddings and sparse BM25 vectors for optimal search quality.

## Architecture

### Hybrid Search Strategy

**Why Hybrid?**
Pure semantic search (V1) had 0% literal text recall - queries for specific names or terms would miss exact matches. V2 combines:

1. **Dense Vectors** - Semantic understanding via neural embeddings
2. **Sparse Vectors** - Exact keyword matching via BM25

**Fusion:** Reciprocal Rank Fusion (RRF) combines both result sets

### Models

**Dense Embeddings:**
- Model: `text-embedding-3-small` (OpenAI)
- Dimensions: 1,536
- Distance: COSINE

**Sparse Embeddings:**
- Model: FastEmbed BM25 (`Qdrant/bm25`)
- Modifier: IDF (computed by Qdrant)

## Pipeline Stages

### 1. Text Cleaning

Removes OCR artifacts and junk content:
- Separator lines (`---`, `===`)
- Excessive whitespace
- Empty documents
- Filters out junk files (<50 chars or all separators)

### 2. Chunking

**Strategy:** 2048 characters / 400 overlap (20%)

Why these numbers:
- 2048 chars ≈ optimal context window for embeddings
- 400 char overlap prevents context loss at boundaries
- Tested against 1024/200 and 3072/512 - best quality/efficiency trade-off

### 3. Dual Embedding

Each chunk gets TWO vectors:

**Dense Vector:**
- OpenAI API call
- Returns 1,536-dim float array
- Captures semantic meaning

**Sparse Vector:**
- FastEmbed BM25 local processing
- Returns term frequency map
- Captures exact keywords

### 4. Upload to Qdrant

**Collection:** `epstein_files_v2`

**Schema:**
```python
{
  "id": int,  # Deterministic hash of string ID
  "vector": {
    "dense": [1536 floats],  # Semantic embedding
    "sparse": {               # BM25 term frequencies
      "indices": [term_ids],
      "values": [frequencies]
    }
  },
  "payload": {
    "text": str,              # Chunk text
    "source_file": str,       # Relative path (portable)
    "source_type": str,       # "text" or "ocr"
    "bates_number": str,      # Document ID
    "chunk_index": int,       # Which chunk (0-indexed)
    "total_chunks": int,      # How many chunks total
    "point_string_id": str    # Unique string ID
  }
}
```

## Key Features

### Resumable Processing

- Progress saved after every batch (100 points)
- Tracks processed Bates numbers in `embeddings_cache_v2/upload_progress.json`
- Use `--resume` flag to continue after interruption

### Concurrent Embedding

- 3 concurrent API workers (configurable)
- Batch size: 100 chunks per API call
- Prevents rate limiting while maximizing throughput

### Test Mode

```bash
python upload_v2.py --test --recreate
```

Processes only 100 files for validation before full upload.

## Configuration

See `config.py` for all settings:

```python
QDRANT_URL = "http://34.42.77.18:6333"
COLLECTION_NAME = "epstein_files_v2"
EMBEDDING_MODEL = "text-embedding-3-small"
CHUNK_SIZE = 2048
CHUNK_OVERLAP = 400
BATCH_SIZE = 100
CONCURRENT_WORKERS = 3
```

## Statistics

From production run:

**Input:**
- Text files: 2,897
- OCR markdown: 23,124
- Total: 26,021 files

**Output:**
- Total chunks: ~43,000
- Junk files filtered: ~500
- Processing time: 2-3 hours
- Collection size: ~1.2 GB

**Search Quality:**
- Literal recall: 100% (vs 0% in V1)
- Semantic recall: Maintained from V1
- Junk in results: <0.5% (vs 2.29% in V1)

## Usage

```bash
# Test mode (100 files)
python upload_v2.py --test --recreate

# Full upload
python upload_v2.py --recreate

# Resume interrupted upload
python upload_v2.py --resume
```

## Next Step

After upload completes, vectors are ready for the RAG application's hybrid search queries.
