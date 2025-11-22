# Epstein Files RAG - Backend

FastAPI backend for the Epstein Files RAG system.

## Setup

1. Create virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Configure environment:
```bash
cp .env.example .env
# Edit .env with your API keys
```

4. Run locally:
```bash
uvicorn app.main:app --reload --port 8080
```

## Docker

Build:
```bash
docker build -t epstein-rag-backend .
```

Run:
```bash
docker run -p 8080:8080 --env-file .env epstein-rag-backend
```

## Deploy to Cloud Run

```bash
# Build and push
gcloud builds submit --tag gcr.io/YOUR_PROJECT_ID/epstein-rag-backend

# Deploy
gcloud run deploy epstein-rag-backend \
  --image gcr.io/YOUR_PROJECT_ID/epstein-rag-backend \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 2 \
  --set-env-vars ANTHROPIC_API_KEY=$ANTHROPIC_API_KEY,OPENROUTER_API_KEY=$OPENROUTER_API_KEY
```

## API Endpoints

- `GET /health` - Health check
- `POST /api/chat/stream` - Streaming chat (SSE)
- `POST /api/document` - Get document by Bates number

## Rate Limiting

- 10 messages per session
- Session expires after 1 hour of inactivity
