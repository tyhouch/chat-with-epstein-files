#!/bin/bash

# Epstein Files RAG - Local Development Startup Script
# This script starts both the backend and frontend servers

set -e

echo "=================================================="
echo "  EPSTEIN FILES RAG - LOCAL DEVELOPMENT"
echo "=================================================="
echo ""

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"
FRONTEND_DIR="$SCRIPT_DIR/frontend"

# Check if backend directory exists
if [ ! -d "$BACKEND_DIR" ]; then
    echo "❌ Backend directory not found: $BACKEND_DIR"
    exit 1
fi

# Check if frontend directory exists
if [ ! -d "$FRONTEND_DIR" ]; then
    echo "❌ Frontend directory not found: $FRONTEND_DIR"
    exit 1
fi

# Start Backend
echo -e "${BLUE}[1/2] Starting Backend (FastAPI)...${NC}"
cd "$BACKEND_DIR"

# Check if venv exists
if [ ! -d "venv" ]; then
    echo -e "${YELLOW}⚠️  Virtual environment not found. Creating...${NC}"
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
else
    source venv/bin/activate
fi

# Check if .env exists
if [ ! -f ".env" ]; then
    echo -e "${YELLOW}⚠️  .env not found. Copying from .env.example...${NC}"
    cp .env.example .env
    echo "⚠️  Please edit backend/.env with your API keys!"
fi

# Start backend in background
echo "   Starting on http://localhost:42068"
nohup python main.py > backend.log 2>&1 &
BACKEND_PID=$!
echo $BACKEND_PID > "$SCRIPT_DIR/.backend.pid"
echo -e "${GREEN}✓ Backend started (PID: $BACKEND_PID)${NC}"
echo ""

# Wait for backend to be ready
echo "   Waiting for backend to be ready..."
for i in {1..30}; do
    if curl -s http://localhost:42068/health > /dev/null 2>&1; then
        echo -e "${GREEN}   ✓ Backend is ready!${NC}"
        break
    fi
    if [ $i -eq 30 ]; then
        echo -e "${YELLOW}   ⚠️  Backend taking longer than expected...${NC}"
    fi
    sleep 1
done
echo ""

# Start Frontend
echo -e "${BLUE}[2/2] Starting Frontend (Next.js)...${NC}"
cd "$FRONTEND_DIR"

# Check if node_modules exists
if [ ! -d "node_modules" ]; then
    echo -e "${YELLOW}⚠️  node_modules not found. Installing...${NC}"
    npm install
fi

# Check if .env.local exists
if [ ! -f ".env.local" ]; then
    echo -e "${YELLOW}⚠️  .env.local not found. Creating...${NC}"
    echo "NEXT_PUBLIC_API_URL=http://localhost:42068" > .env.local
fi

# Start frontend in background
echo "   Starting on http://localhost:42069"
PORT=42069 nohup npm run dev > frontend.log 2>&1 &
FRONTEND_PID=$!
echo $FRONTEND_PID > "$SCRIPT_DIR/.frontend.pid"
echo -e "${GREEN}✓ Frontend started (PID: $FRONTEND_PID)${NC}"
echo ""

# Wait for frontend to be ready
echo "   Waiting for frontend to be ready..."
for i in {1..30}; do
    if curl -s http://localhost:42069 > /dev/null 2>&1; then
        echo -e "${GREEN}   ✓ Frontend is ready!${NC}"
        break
    fi
    if [ $i -eq 30 ]; then
        echo -e "${YELLOW}   ⚠️  Frontend taking longer than expected...${NC}"
    fi
    sleep 1
done
echo ""

echo "=================================================="
echo -e "${GREEN}✓ All services started successfully!${NC}"
echo "=================================================="
echo ""
echo "📍 Access the application:"
echo "   Frontend: http://localhost:42069"
echo "   Backend:  http://localhost:42068"
echo "   API Docs: http://localhost:42068/docs"
echo ""
echo "📝 Logs:"
echo "   Backend:  $BACKEND_DIR/backend.log"
echo "   Frontend: $FRONTEND_DIR/frontend.log"
echo ""
echo "To stop all services, run:"
echo "   ./stop.sh"
echo ""
