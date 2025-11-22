# Deployment Plan

## Overview
Deploy the Epstein Files RAG application with:
- **Backend**: GCP Cloud Run (containerized FastAPI)
- **Frontend**: Vercel (Next.js)

## GCP Backend Deployment

### Configuration
- **Project ID**: `govai-478623`
- **Region**: `us-central1` (same as Qdrant VM and GCS bucket)
- **Service**: Cloud Run
- **Service Name**: `epstein-files-backend`
- **Container Registry**: Artifact Registry (us-central1)
- **Port**: 8080 (Cloud Run standard)

### Infrastructure Location
All infrastructure is in `us-central1` for optimal performance:
- **Qdrant**: VM instance `qdrant-vm` at `34.42.77.18:6333` (us-central1-a)
- **GCS Bucket**: `epstein-files-govai` (US-CENTRAL1)
- **Cloud Run**: Will deploy to us-central1

### Environment Variables (Secrets)
The following secrets need to be configured in Cloud Run:
```
ANTHROPIC_API_KEY=<from-backend/.env>
OPENAI_API_KEY=<from-backend/.env>
OPENROUTER_API_KEY=<from-backend/.env>
QDRANT_URL=http://34.42.77.18:6333
QDRANT_COLLECTION=epstein_files_v2
GCP_BUCKET_NAME=epstein-files-govai
EMBEDDING_MODEL=text-embedding-3-small
PORT=8080
BASE_DIR=
```

### Deployment Steps
1. Build Docker image from `backend/Dockerfile`
2. Tag and push to Artifact Registry
3. Deploy to Cloud Run with environment variables
4. Configure to allow unauthenticated access (public API)
5. Get Cloud Run service URL

### Deployment Script: `deploy_backend.sh`
- Build Docker image
- Push to Artifact Registry (`us-central1-docker.pkg.dev/govai-478623/epstein-files/backend`)
- Deploy to Cloud Run with all env vars
- Output the deployed service URL

## Vercel Frontend Deployment

### Configuration
- **Project Name**: `epstein-files-chat`
- **Framework**: Next.js 15.5.6
- **Build Command**: `npm run build`
- **Output Directory**: `.next`

### Environment Variables
```
NEXT_PUBLIC_API_URL=<cloud-run-url>
```
This will be set to the Cloud Run service URL after backend deployment.

### Deployment Steps
1. Create new Vercel project
2. Link to frontend directory
3. Set environment variable `NEXT_PUBLIC_API_URL` to Cloud Run URL
4. Deploy

### Deployment Script: `deploy_frontend.sh`
- Set NEXT_PUBLIC_API_URL to Cloud Run URL
- Deploy to Vercel
- Output the deployed frontend URL

## Security & Open Source Considerations

### Files to .gitignore
```
# Deployment scripts (contain project-specific info)
deploy_backend.sh
deploy_frontend.sh

# Environment files with secrets
backend/.env
frontend/.env.local

# GCP credentials
*.json
gcp-key.json
service-account-key.json

# Deployment configs
.deploy/
```

### Files to Keep
```
backend/.env.example      # Template without secrets
frontend/.env.local.example  # Template without secrets
backend/Dockerfile        # Generic Docker config
backend/requirements.txt  # Python dependencies
frontend/package.json     # Node dependencies
README.md                 # Public documentation
```

## Post-Deployment

### Backend Verification
- Health check: `GET <cloud-run-url>/health`
- API docs: `GET <cloud-run-url>/docs`

### Frontend Verification
- Open Vercel URL
- Test chat functionality
- Verify backend API connection

### CORS Configuration
Backend is already configured to accept requests from any origin:
```python
allow_origins=settings.cors_origins
```
Verify this includes the Vercel frontend URL.

## Rollback Plan
- Backend: Revert to previous Cloud Run revision
- Frontend: Revert deployment in Vercel dashboard

## Estimated Costs
- **Cloud Run**: Pay per request (100 concurrent requests, 2GB memory)
- **Artifact Registry**: ~$0.10/GB/month for storage
- **Vercel**: Free tier for hobby projects
- **Qdrant VM**: Already running (existing cost)
- **GCS**: Already in use (existing cost)

---

## Deployment Results ✅

### Backend (Cloud Run)
- **Status**: ✅ Deployed and Running
- **URL**: https://epstein-files-backend-966146105502.us-central1.run.app
- **Health Check**: https://epstein-files-backend-966146105502.us-central1.run.app/health
- **API Docs**: https://epstein-files-backend-966146105502.us-central1.run.app/docs
- **Service Name**: `epstein-files-backend`
- **Region**: `us-central1`
- **Image**: `us-central1-docker.pkg.dev/govai-478623/epstein-files/backend:latest`
- **Resources**: 2GB memory, 2 vCPU
- **Note**: BM25 model is pre-downloaded in the Docker image for faster startup

### Frontend (Vercel)
- **Status**: ✅ Deployed and Running
- **Production URLs**:
  - https://epstein-files-chat.vercel.app (primary)
  - https://epstein-files-chat-thunderbird-labs.vercel.app
  - https://epstein-files-chat-tyhouch-thunderbird-labs.vercel.app
- **Project**: `epstein-files-chat`
- **Framework**: Next.js 15.5.6 with Turbopack
- **Backend API**: Connected to Cloud Run backend

### Repository Setup
- **Git**: Initialized
- **Gitignore**: Configured to exclude secrets and deployment scripts
- **Environment Templates**: `.env.example` files created for both backend and frontend

### Deployment Scripts
- ✅ `deploy_backend.sh` - Builds and deploys backend to Cloud Run
- ✅ `deploy_frontend.sh` - Deploys frontend to Vercel
- Both scripts are gitignored for security

### Next Steps
1. Test the application end-to-end at https://epstein-files-chat.vercel.app
2. Configure custom domain if needed (in Vercel dashboard)
3. Monitor Cloud Run logs for any issues
4. Set up monitoring/alerts if needed
