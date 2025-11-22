# Epstein Files RAG System - Production Architecture Plan

## Overview

Migrate the current demo to a production-ready application with:
- **Backend**: FastAPI on GCP Cloud Run (Docker)
- **Frontend**: Next.js on Vercel
- **Database**: Qdrant on GCP (existing: `http://34.42.77.18:6333`)
- **Storage**: GCP Cloud Storage (existing: `gs://epstein-files-govai/`)
- **Access**: Public demo (no authentication)
- **Rate Limiting**: 10 messages per session

---

## Architecture Diagram

```
┌─────────────────┐
│                 │
│  User Browser   │
│                 │
└────────┬────────┘
         │
         │ HTTPS
         ▼
┌─────────────────────────┐
│                         │
│  Next.js Frontend       │
│  (Vercel)               │
│  - Chat UI              │
│  - Document Viewer      │
│  - SSE Stream Handler   │
│                         │
└───────────┬─────────────┘
            │
            │ API Calls (HTTPS)
            ▼
┌─────────────────────────┐
│                         │
│  FastAPI Backend        │
│  (GCP Cloud Run)        │
│  - Streaming API        │
│  - Rate Limiting        │
│  - Tool Execution       │
│                         │
└──┬──────────────────┬───┘
   │                  │
   │ Query            │ Fetch
   ▼                  ▼
┌──────────────┐  ┌─────────────────┐
│              │  │                 │
│  Qdrant DB   │  │  GCP Storage    │
│  (GCP)       │  │  (Public Read)  │
│              │  │  - Images       │
│  Collection: │  │  - Text Files   │
│  epstein_    │  │                 │
│  files_v2    │  │                 │
│              │  │                 │
└──────────────┘  └─────────────────┘
   │
   │ Embed
   ▼
┌──────────────┐
│              │
│  OpenRouter  │
│  API         │
│  (Qwen       │
│   Embedding) │
│              │
└──────────────┘

┌──────────────┐
│              │
│  Anthropic   │
│  API         │
│  (Claude     │
│   Haiku 4.5) │
│              │
└──────────────┘
```

---

## 1. Backend Structure (FastAPI)

### Directory Structure
```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI app entry point
│   ├── config.py            # Configuration management
│   ├── api/
│   │   ├── __init__.py
│   │   ├── chat.py          # Chat streaming endpoint
│   │   ├── document.py      # Document retrieval endpoint
│   │   └── health.py        # Health check endpoint
│   ├── services/
│   │   ├── __init__.py
│   │   ├── search.py        # Hybrid search service
│   │   ├── claude.py        # Claude API service
│   │   ├── storage.py       # GCP storage service
│   │   └── rate_limiter.py  # Rate limiting service
│   ├── models/
│   │   ├── __init__.py
│   │   ├── chat.py          # Pydantic models for chat
│   │   └── document.py      # Pydantic models for documents
│   └── utils/
│       ├── __init__.py
│       └── session.py       # Session management
├── Dockerfile
├── requirements.txt
├── .env.example
└── README.md
```

### Key Components

#### 1.1 API Endpoints

**`POST /api/chat/stream`**
- Accepts: `{ message: string, session_id: string }`
- Returns: Server-Sent Events stream
- Events: `tool_start`, `tool_execute`, `tool_result`, `text`, `done`, `error`
- Rate Limit: 10 messages per `session_id`

**`POST /api/document`**
- Accepts: `{ bates_number: string }`
- Returns: Document with text content and base64 image

**`GET /api/health`**
- Health check for Cloud Run
- Returns: `{ status: "healthy", qdrant: boolean, storage: boolean }`

#### 1.2 Rate Limiting Strategy

**Session-Based Limiting**:
```python
# In-memory store (sufficient for single Cloud Run instance)
session_store = {
    "session_id": {
        "message_count": 0,
        "created_at": timestamp,
        "last_message_at": timestamp
    }
}

# Middleware
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path == "/api/chat/stream":
        session_id = request.body.session_id

        # Check if session exists
        if session_id not in session_store:
            session_store[session_id] = {
                "message_count": 0,
                "created_at": time.time()
            }

        session = session_store[session_id]

        # Check limit
        if session["message_count"] >= 10:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please refresh the page to start a new session."
            )

        # Increment counter
        session["message_count"] += 1
        session["last_message_at"] = time.time()

    return await call_next(request)

# Cleanup old sessions (TTL: 1 hour)
async def cleanup_sessions():
    while True:
        current_time = time.time()
        for session_id in list(session_store.keys()):
            if current_time - session_store[session_id]["last_message_at"] > 3600:
                del session_store[session_id]
        await asyncio.sleep(300)  # Every 5 minutes
```

**Why In-Memory?**:
- Simple and fast
- Cloud Run instances are stateless but can handle single-session state
- For multiple instances, could upgrade to Redis later
- TTL cleanup prevents memory leaks

#### 1.3 Environment Variables

```bash
# .env
ANTHROPIC_API_KEY=sk-...
OPENROUTER_API_KEY=sk-...
QDRANT_URL=http://34.42.77.18:6333
QDRANT_COLLECTION=epstein_files_v2
GCP_BUCKET_NAME=epstein-files-govai
EMBEDDING_MODEL=qwen/qwen3-embedding-8b
CORS_ORIGINS=https://your-app.vercel.app,http://localhost:3000
```

#### 1.4 Docker Configuration

```dockerfile
# Dockerfile
FROM python:3.10-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Google Cloud SDK (for gsutil)
RUN curl https://sdk.cloud.google.com | bash
ENV PATH=$PATH:/root/google-cloud-sdk/bin

# Copy requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app/ app/

# Expose port
EXPOSE 8080

# Start server
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
```

#### 1.5 CORS Configuration

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://your-app.vercel.app",
        "http://localhost:3000"  # For local development
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

---

## 2. Frontend Structure (Next.js)

### Directory Structure
```
frontend/
├── app/
│   ├── layout.tsx           # Root layout
│   ├── page.tsx             # Home page (chat interface)
│   └── globals.css          # Global styles
├── components/
│   ├── ChatPanel.tsx        # Main chat interface
│   ├── MessageList.tsx      # Message display
│   ├── MessageInput.tsx     # Input field + send button
│   ├── ToolCallIndicator.tsx  # Tool execution UI
│   ├── DocumentPanel.tsx    # Document viewer sidebar
│   └── BatesCitation.tsx    # Clickable citation component
├── hooks/
│   ├── useChat.ts           # Chat state management
│   ├── useSSE.ts            # Server-Sent Events handler
│   └── useSession.ts        # Session ID management
├── lib/
│   ├── api.ts               # API client functions
│   └── types.ts             # TypeScript types
├── public/
│   └── favicon.ico
├── .env.local.example
├── next.config.js
├── package.json
├── tsconfig.json
└── README.md
```

### Key Components

#### 2.1 Session Management

```typescript
// hooks/useSession.ts
import { useEffect, useState } from 'react';

export function useSession() {
  const [sessionId, setSessionId] = useState<string | null>(null);

  useEffect(() => {
    // Check if session exists in localStorage
    let id = localStorage.getItem('session_id');

    if (!id) {
      // Generate new session ID
      id = crypto.randomUUID();
      localStorage.setItem('session_id', id);
    }

    setSessionId(id);
  }, []);

  const resetSession = () => {
    const newId = crypto.randomUUID();
    localStorage.setItem('session_id', newId);
    setSessionId(newId);
  };

  return { sessionId, resetSession };
}
```

#### 2.2 SSE Streaming

```typescript
// hooks/useSSE.ts
export function useSSE(
  url: string,
  options: { sessionId: string; message: string }
) {
  const [messages, setMessages] = useState([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState(null);

  const sendMessage = async () => {
    setIsStreaming(true);

    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(options)
    });

    const reader = response.body.getReader();
    const decoder = new TextDecoder();

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      const chunk = decoder.decode(value);
      const lines = chunk.split('\n');

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const data = JSON.parse(line.slice(6));

          switch (data.type) {
            case 'tool_start':
              // Update UI with tool indicator
              break;
            case 'text':
              // Append text to current message
              break;
            case 'done':
              // Mark streaming complete
              setIsStreaming(false);
              break;
            case 'error':
              setError(data.error);
              setIsStreaming(false);
              break;
          }
        }
      }
    }
  };

  return { messages, isStreaming, error, sendMessage };
}
```

#### 2.3 Rate Limit UI

```typescript
// components/ChatPanel.tsx
export function ChatPanel() {
  const { sessionId, resetSession } = useSession();
  const [messageCount, setMessageCount] = useState(0);

  const handleSend = async (message: string) => {
    if (messageCount >= 10) {
      alert('You have reached the 10-message limit. Please refresh to continue.');
      return;
    }

    try {
      await sendMessage(message, sessionId);
      setMessageCount(prev => prev + 1);
    } catch (error) {
      if (error.status === 429) {
        alert('Rate limit exceeded. Refreshing session...');
        resetSession();
        window.location.reload();
      }
    }
  };

  return (
    <div>
      <MessageList messages={messages} />
      <MessageInput
        onSend={handleSend}
        disabled={messageCount >= 10}
        remainingMessages={10 - messageCount}
      />
    </div>
  );
}
```

#### 2.4 Environment Variables

```bash
# .env.local
NEXT_PUBLIC_API_URL=http://localhost:8080  # Local dev
# NEXT_PUBLIC_API_URL=https://your-backend.run.app  # Production
```

---

## 3. Infrastructure & Deployment

### 3.1 GCP Cloud Run (Backend)

**Deployment Steps**:
```bash
# 1. Build Docker image
gcloud builds submit --tag gcr.io/YOUR_PROJECT_ID/epstein-rag-backend

# 2. Deploy to Cloud Run
gcloud run deploy epstein-rag-backend \
  --image gcr.io/YOUR_PROJECT_ID/epstein-rag-backend \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 2 \
  --timeout 300 \
  --set-env-vars ANTHROPIC_API_KEY=$ANTHROPIC_API_KEY,OPENROUTER_API_KEY=$OPENROUTER_API_KEY
```

**Cloud Run Configuration**:
- **Memory**: 2GB (for BM25 model + embeddings)
- **CPU**: 2 vCPUs
- **Timeout**: 300s (for long-running searches)
- **Concurrency**: 80 (default)
- **Min Instances**: 0 (scale to zero when idle)
- **Max Instances**: 10

### 3.2 Vercel (Frontend)

**Deployment**:
1. Push frontend code to GitHub
2. Connect Vercel to repository
3. Set environment variables in Vercel dashboard:
   - `NEXT_PUBLIC_API_URL=https://your-backend.run.app`
4. Deploy automatically on push to `main`

**Vercel Configuration** (`vercel.json`):
```json
{
  "buildCommand": "npm run build",
  "outputDirectory": ".next",
  "framework": "nextjs",
  "regions": ["iad1"]
}
```

### 3.3 GCP Storage Bucket Permissions

**Task**: Verify `gs://epstein-files-govai/` has public read access

**Commands to Check**:
```bash
# Check current IAM policy
gsutil iam get gs://epstein-files-govai

# Set public read access (if not already set)
gsutil iam ch allUsers:objectViewer gs://epstein-files-govai

# Verify specific object access
gsutil ls -L gs://epstein-files-govai/IMAGES/001/HOUSE_OVERSIGHT_010000.jpg
```

**Expected Permissions**:
- `allUsers`: `roles/storage.objectViewer` (read access)
- No public write access

### 3.4 Qdrant on GCP

**Current Setup**:
- URL: `http://34.42.77.18:6333`
- Collection: `epstein_files_v2`
- **No changes needed**

**Security Note**:
- Currently accessible via HTTP
- Consider adding VPC firewall rules to restrict access to Cloud Run instance
- Or upgrade to HTTPS with authentication

---

## 4. Development Workflow

### 4.1 Local Development

**Backend**:
```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # Fill in API keys
uvicorn app.main:app --reload --port 8080
```

**Frontend**:
```bash
cd frontend
npm install
cp .env.local.example .env.local  # Set NEXT_PUBLIC_API_URL=http://localhost:8080
npm run dev
```

### 4.2 Testing

**Backend Tests**:
```bash
# Unit tests
pytest tests/

# Integration tests
pytest tests/integration/

# Load testing
locust -f tests/load_test.py
```

**Frontend Tests**:
```bash
# Component tests
npm run test

# E2E tests
npm run test:e2e
```

### 4.3 CI/CD Pipeline

**GitHub Actions** (`.github/workflows/deploy.yml`):
```yaml
name: Deploy

on:
  push:
    branches: [main]

jobs:
  deploy-backend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - name: Setup Cloud SDK
        uses: google-github-actions/setup-gcloud@v0
      - name: Build and Deploy
        run: |
          gcloud builds submit --tag gcr.io/$PROJECT_ID/backend
          gcloud run deploy backend --image gcr.io/$PROJECT_ID/backend

  deploy-frontend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - name: Deploy to Vercel
        uses: amondnet/vercel-action@v20
        with:
          vercel-token: ${{ secrets.VERCEL_TOKEN }}
          vercel-org-id: ${{ secrets.VERCEL_ORG_ID }}
          vercel-project-id: ${{ secrets.VERCEL_PROJECT_ID }}
```

---

## 5. Migration Steps

**Strategy**: Get full stack working locally first, then deploy to production.

### Phase 1: Backend Setup ✅ COMPLETED
1. ✅ Create `backend/` directory structure
2. ✅ Migrate FastAPI code from `demo/app.py`
   - Modular structure with services/, api/, models/, utils/
   - **Note**: `main.py` is in backend root (not app/main.py)
   - Fixed imports in chat.py to use `from main import ...`
3. ✅ Implement rate limiting middleware
   - Session-based in-memory store
   - 10 messages per session, 1-hour TTL
4. ✅ Add health check endpoint
   - GET /health returns {"status": "ok", "version": "1.0.0"}
5. ✅ Create Dockerfile
   - Fixed CMD to use `uvicorn main:app` (not app.main:app)
   - Includes Google Cloud SDK for gsutil
6. ✅ Test backend locally
   - All endpoints working (health, root, chat/stream)
   - SSE streaming verified with tool execution
   - Hybrid search (Qdrant + BM25) working
   - Claude API integration working

### Phase 2: Frontend Setup - **NEXT**
1. 🔲 Create Next.js project with TypeScript
2. 🔲 Implement chat UI components
   - ChatPanel, MessageList, MessageInput
   - ToolCallIndicator for showing tool execution
   - DocumentPanel for viewing documents
3. 🔲 Add SSE streaming handler
   - Connect to backend /api/chat/stream
   - Handle all event types (tool_start, text, done, error)
4. 🔲 Implement session management
   - Generate session ID on first load
   - Store in localStorage
   - Track message count
5. 🔲 Add rate limit UI indicators
   - Show remaining messages (X/10)
   - Disable input when limit reached
   - Show refresh prompt
6. 🔲 Make Bates citations clickable
   - Detect [BATES-XXXXX] pattern
   - Convert to clickable links
   - Fetch and display document on click
7. 🔲 Style with Tailwind CSS
8. 🔲 Test locally with backend
   - Full chat flow working
   - Tool execution visible
   - Document viewing working
   - Rate limiting working

### Phase 3: Local Integration & Testing
1. 🔲 End-to-end testing locally
   - Multiple chat sessions
   - Rate limit enforcement
   - Error handling
   - Document retrieval
2. 🔲 Fix bugs and edge cases
3. 🔲 Performance testing locally
4. 🔲 Polish UI/UX
5. 🔲 Verify all features working

### Phase 4: Production Deployment
1. 🔲 Verify GCP bucket has public read access
2. 🔲 Deploy backend to Cloud Run (staging)
   - Build and push Docker image
   - Deploy with environment variables
   - Test staging endpoint
3. 🔲 Deploy frontend to Vercel (staging)
   - Connect to staging backend
   - Test full flow
4. 🔲 Deploy to production
   - Backend to Cloud Run (production)
   - Frontend to Vercel (production)
5. 🔲 Set up monitoring and logging
6. 🔲 Launch!

### Phase 5: Post-Launch (Optional)
1. 🔲 Configure custom domain (if needed)
2. 🔲 Add analytics
3. 🔲 Set up error tracking
4. 🔲 Performance monitoring

---

## 6. Monitoring & Logging

### 6.1 Cloud Run Logs
- Automatic logging to Cloud Logging
- Set up log-based metrics for:
  - Request count
  - Error rate
  - Response latency
  - Rate limit hits

### 6.2 Vercel Analytics
- Enable Vercel Analytics for frontend metrics
- Track:
  - Page views
  - User sessions
  - Performance metrics

### 6.3 Error Tracking
- Consider adding Sentry for error tracking (optional)
- Or use Cloud Error Reporting

---

## 7. Cost Estimate

### Monthly Costs (assuming moderate usage):

**GCP Cloud Run**:
- 100K requests/month @ $0.40/million = $0.04
- 2GB RAM × 1000 hours/month @ $0.0000025/GB-second = $18
- 2 vCPU × 1000 hours/month @ $0.00001/vCPU-second = $72
- **Total**: ~$90/month

**Vercel**:
- Pro plan: $20/month (includes 100GB bandwidth)
- Or Free tier if under limits

**Qdrant** (already running on GCP Compute Engine):
- Existing cost (not changing)

**GCP Storage**:
- Storage: ~$20/month (existing)
- Egress: Varies by usage

**APIs**:
- Anthropic: Depends on usage (Claude Haiku is cheap)
- OpenRouter: Depends on embedding usage

**Total Estimated Cost**: ~$130-150/month (excluding API usage)

---

## 8. Future Enhancements

### Phase 2 Features (Post-Launch):
- [ ] User authentication (optional)
- [ ] Save chat history to database
- [ ] Export chat as PDF/markdown
- [ ] Analytics dashboard
- [ ] Advanced search filters
- [ ] Multi-language support
- [ ] Mobile app

### Performance Optimizations:
- [ ] Redis for session store (if multiple Cloud Run instances)
- [ ] CDN for document images
- [ ] Response caching
- [ ] Database connection pooling

### Security Enhancements:
- [ ] HTTPS for Qdrant
- [ ] VPC for internal services
- [ ] API key rotation
- [ ] DDoS protection

---

## 9. Open Questions / Decisions Needed

1. **Custom Domain**: Do you want a custom domain? (e.g., `epstein-files.example.com`)
2. **Analytics**: Do you want user analytics? (Vercel Analytics, Google Analytics, etc.)
3. **Error Tracking**: Sentry or Cloud Error Reporting?
4. **Monitoring**: Set up alerts for errors/downtime?
5. **Backup Strategy**: Backup conversation history or rate limit data?

---

## Summary

This architecture provides:
- ✅ Scalable backend on Cloud Run
- ✅ Fast, global frontend on Vercel
- ✅ Public access with rate limiting
- ✅ Existing Qdrant and GCP Storage integration
- ✅ Simple deployment workflow
- ✅ Low operational overhead
- ✅ Cost-effective (~$150/month)

**Next Steps**:
1. Review and approve this plan
2. Start Phase 1 (Backend Setup)
3. Verify GCP bucket permissions
4. Set up GitHub repository structure
