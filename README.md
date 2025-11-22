# Chat with Epstein Files

An open-source RAG (Retrieval-Augmented Generation) system for searching and analyzing the publicly released Jeffrey Epstein court documents.

**Live Demo:** https://ai-gov.us/chat-with-epstein-files

## Overview

This project provides intelligent search and question-answering capabilities over the Epstein Files - a collection of ~26,000 court documents released to the public. The system uses hybrid vector search (semantic + keyword) to find relevant information and Claude AI to synthesize answers with proper citations.

## Source Data

All source documents are publicly accessible in Google Cloud Storage:

**Bucket:** `gs://epstein-files-govai` (public read access)

**Contents:**
- `TEXT/` - Original text transcripts (~2,900 files)
- `IMAGES/` - Scanned document images (~23,000 JPG/TIF files)
- `processed/images_extracted/` - OCR-extracted markdown from images
- `visualizer/` - 3D visualization data

**Total Size:** ~15 GB
**Public Access:** Files can be accessed via:
- GCS browser: `https://console.cloud.google.com/storage/browser/epstein-files-govai`
- Direct URLs: `https://storage.googleapis.com/epstein-files-govai/[path]`

## Architecture

### System Components

```
┌─────────────────────────────────────────────────────────────┐
│                         Frontend                             │
│                  Next.js 15.5.6 + React                      │
│              Deployed on Vercel (ai-gov.us)                  │
└────────────────────────────┬────────────────────────────────┘
                             │ HTTPS/SSE
┌────────────────────────────▼────────────────────────────────┐
│                         Backend                              │
│                  FastAPI + Python 3.10                       │
│            Deployed on GCP Cloud Run (us-central1)           │
│                                                              │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐       │
│  │   Claude    │  │   Qdrant     │  │     GCS      │       │
│  │  Sonnet 4   │  │Vector Search │  │   Storage    │       │
│  └─────────────┘  └──────────────┘  └──────────────┘       │
└─────────────────────────────────────────────────────────────┘
```

### Key Technologies

**Frontend:**
- Next.js 15.5.6 with Turbopack
- React Server Components
- Server-Sent Events (SSE) for streaming
- TailwindCSS for styling

**Backend:**
- FastAPI for async API endpoints
- Anthropic Claude Sonnet 4 for Q&A
- Qdrant for vector search (hybrid: dense + BM25)
- Google Cloud Storage for document retrieval
- Session-based rate limiting

**Infrastructure:**
- Frontend: Vercel (serverless)
- Backend: GCP Cloud Run (containerized)
- Vector DB: Qdrant VM (GCP Compute Engine, us-central1)
- Storage: GCS (public bucket, us-central1)

## Data Processing Pipelines

### 1. Image Preprocessing

Converts scanned document images to searchable text using vision language models.

**Location:** `preprocessing-pipeline/`

**Process:**
- Input: 23,000+ scanned images (JPG/TIF)
- Model: `nvidia/nemotron-nano-12b-v2-vl` via OpenRouter
- Output: Markdown files with extracted text
- Concurrency: 300 parallel requests
- Duration: ~6-8 hours

**Key Features:**
- Preserves document formatting (tables, lists)
- Identifies people in photographs
- Marks redacted sections
- Extracts metadata (Bates numbers, dates)

See `preprocessing-pipeline/README.md` for details.

### 2. Embeddings & Vector Database

Converts documents into searchable vectors using hybrid dense + sparse embeddings.

**Location:** `embeddings-pipeline/`

**Process:**
- Input: 26,000 documents (text + OCR markdown)
- Chunking: 2048 chars / 400 overlap
- Dense embeddings: OpenAI `text-embedding-3-small` (1,536-dim)
- Sparse embeddings: FastEmbed BM25
- Upload: Qdrant with hybrid vectors
- Duration: ~2-3 hours

**Hybrid Search:**
- Dense vectors: Semantic understanding
- Sparse vectors: Exact keyword matching
- Fusion: Reciprocal Rank Fusion (RRF)

**Results:**
- Total vectors: ~43,000 chunks
- Literal recall: 100% (vs 0% semantic-only)
- Collection size: ~1.2 GB

See `embeddings-pipeline/README.md` for details.

## Application Deployment

### Quick Start (Local)

**Prerequisites:**
- Python 3.10+
- Node.js 18+
- API Keys: Anthropic, OpenAI

```bash
# Clone repository
git clone [repo-url]
cd application

# Configure environment
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
# Edit .env files with your API keys

# Start everything
./start.sh
```

**Access:**
- Frontend: http://localhost:42069
- Backend: http://localhost:42068
- API Docs: http://localhost:42068/docs

### Production Deployment

**Backend to GCP Cloud Run:**
```bash
./deploy_backend.sh
```

**Frontend to Vercel:**
```bash
./deploy_frontend.sh
```

See detailed deployment instructions in `plan/deployment.md`.

## Features

### Chat Interface

- Stream responses in real-time
- View research process (tool calls)
- Click Bates citations to view source documents
- Session-based rate limiting (10 messages)

### Document Viewer

- Sliding panel UI
- Displays original text or scanned images
- Direct links to GCS public URLs
- Metadata: source file, type, page numbers

### 3D Data Visualizer

- Interactive 3D visualization of document embeddings
- Cluster exploration
- Navigate via classification banner

### Search Capabilities

**Hybrid Search:**
- Semantic: "flights to Caribbean islands"
- Keyword: "Bubba", "Prince Andrew"
- Combined: Best of both approaches

**Agentic Research:**
- Claude autonomously searches vector DB
- Retrieves full documents when needed
- Synthesizes multi-document answers
- Cites sources with clickable Bates numbers

## Project Structure

```
application/
├── backend/                    # FastAPI backend
│   ├── app/
│   │   ├── api/               # API endpoints (chat, document)
│   │   ├── services/          # Claude, search, storage
│   │   ├── models/            # Pydantic schemas
│   │   └── utils/             # Helpers
│   ├── Dockerfile             # Cloud Run container
│   └── requirements.txt
│
├── frontend/                  # Next.js frontend
│   ├── app/                   # Routes and pages
│   ├── components/            # React components
│   ├── hooks/                 # Custom hooks
│   ├── lib/                   # API client
│   └── public/                # Static assets
│
├── preprocessing-pipeline/    # Image OCR pipeline
│   ├── process_images.py      # Vision model processing
│   └── README.md
│
├── embeddings-pipeline/       # Vector DB pipeline
│   ├── upload_v2.py           # Chunking + embedding + upload
│   ├── config.py              # Pipeline configuration
│   └── README.md
│
├── plan/                      # Architecture docs
│   ├── deployment.md
│   └── document-viewer-investigation.md
│
├── deploy_backend.sh          # GCP deployment
├── deploy_frontend.sh         # Vercel deployment
├── start.sh                   # Local startup
└── stop.sh                    # Local shutdown
```

## Development

### Backend Development

```bash
cd backend
source venv/bin/activate
uvicorn main:app --reload --port 42068
```

**Environment Variables:**
- `ANTHROPIC_API_KEY` - Claude API access
- `OPENAI_API_KEY` - Embeddings generation
- `QDRANT_URL` - Vector database URL
- `GCP_BUCKET_NAME` - Storage bucket name

### Frontend Development

```bash
cd frontend
npm install
PORT=42069 npm run dev
```

**Environment Variables:**
- `NEXT_PUBLIC_API_URL` - Backend API endpoint

### Running Tests

```bash
# Backend tests
cd backend
pytest

# Frontend tests
cd frontend
npm test
```

## API Documentation

### Chat Endpoint

```
POST /api/chat/stream
Content-Type: application/json

{
  "session_id": "uuid",
  "message": "Who attended meetings at Epstein's residence?",
  "conversation_history": []
}

Response: Server-Sent Events (SSE)
- type: tool_start, tool_execute, tool_result
- type: text (streaming answer)
- type: done (final response with citations)
```

### Document Endpoint

```
POST /api/document
Content-Type: application/json

{
  "bates_number": "HOUSE_OVERSIGHT_025939"
}

Response: JSON
{
  "bates_number": "HOUSE_OVERSIGHT_025939",
  "text": "...",
  "source_file": "TEXT/001/HOUSE_OVERSIGHT_025939.txt",
  "source_type": "text",
  "has_image": true,
  "image_base64": "...",
  "gcp_url": "gs://epstein-files-govai/TEXT/001/..."
}
```

Full API documentation: http://localhost:42068/docs

## Agent System Prompt

The Claude agent uses a specialized system prompt that:
- Focuses on factual, citation-backed responses
- Uses efficient research (3-5 tool calls typical)
- Provides Bates number citations for all claims
- Avoids editorial disclaimers or speculation
- Presents information directly from documents

See `backend/app/services/claude.py:21-62` for full prompt.

## Contributing

This is an open-source project. Contributions welcome!

**Areas for improvement:**
- Enhanced document parsing (tables, images)
- Additional data visualizations
- Improved citation extraction
- Multi-language support
- Export/sharing features

## License

MIT License - See LICENSE file

## Acknowledgments

- Source documents: Public court records
- Vector search: Qdrant
- AI models: Anthropic Claude, OpenAI embeddings
- Infrastructure: Google Cloud Platform, Vercel

## Contact

For questions or issues, please open a GitHub issue.
