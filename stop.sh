#!/bin/bash

# Epstein Files RAG - Stop Local Development Servers

set -e

echo "=================================================="
echo "  STOPPING EPSTEIN FILES RAG SERVICES"
echo "=================================================="
echo ""

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Stop backend
if [ -f "$SCRIPT_DIR/.backend.pid" ]; then
    BACKEND_PID=$(cat "$SCRIPT_DIR/.backend.pid")
    if ps -p $BACKEND_PID > /dev/null 2>&1; then
        echo -e "${YELLOW}Stopping backend (PID: $BACKEND_PID)...${NC}"
        kill $BACKEND_PID 2>/dev/null || true
        echo -e "${GREEN}✓ Backend stopped${NC}"
    else
        echo -e "${YELLOW}⚠️  Backend process not found (PID: $BACKEND_PID)${NC}"
    fi
    rm "$SCRIPT_DIR/.backend.pid"
else
    echo -e "${YELLOW}⚠️  No backend PID file found${NC}"
fi

# Stop frontend
if [ -f "$SCRIPT_DIR/.frontend.pid" ]; then
    FRONTEND_PID=$(cat "$SCRIPT_DIR/.frontend.pid")
    if ps -p $FRONTEND_PID > /dev/null 2>&1; then
        echo -e "${YELLOW}Stopping frontend (PID: $FRONTEND_PID)...${NC}"
        kill $FRONTEND_PID 2>/dev/null || true
        echo -e "${GREEN}✓ Frontend stopped${NC}"
    else
        echo -e "${YELLOW}⚠️  Frontend process not found (PID: $FRONTEND_PID)${NC}"
    fi
    rm "$SCRIPT_DIR/.frontend.pid"
else
    echo -e "${YELLOW}⚠️  No frontend PID file found${NC}"
fi

# Also kill any processes on the ports (backup cleanup)
echo ""
echo "Checking for any remaining processes on ports 42068 and 42069..."
lsof -ti:42068 | xargs kill -9 2>/dev/null || true
lsof -ti:42069 | xargs kill -9 2>/dev/null || true

echo ""
echo -e "${GREEN}✓ All services stopped${NC}"
echo ""
