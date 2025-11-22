# Document Viewer Bug Investigation

## Issue Description
User reports that clicking on a Bates number shows the **wrong document** in the document viewer. The displayed document does not match the Bates number that was clicked.

## System Architecture Flow

### 1. Frontend Click Flow
**File: `components/ChatPanel.tsx`**
- Lines 29-35: Global `window.handleBatesClick` function is registered
- Lines 44-47: Local `handleBatesClick` function (duplicate of the global one)
- **Action**: Both functions call `setSelectedBates(batesNumber)` and `setDocumentPanelOpen(true)`

**File: `lib/utils.ts`**
- Lines 37-48: Bates numbers are rendered with inline `onclick="window.handleBatesClick('${batesNumber}')"` handlers
- The Bates number is embedded directly in the onclick attribute

### 2. Document Panel State Management
**File: `components/DocumentPanel.tsx`**
- **State Variables:**
  - `document`: Stores the currently displayed document
  - `loading`: Loading indicator
  - `error`: Error state

- **Lines 24-28: Critical useEffect**
  ```typescript
  useEffect(() => {
    if (isOpen && batesNumber) {
      fetchDocument(batesNumber);
    }
  }, [isOpen, batesNumber]);
  ```
  - Triggers when `isOpen` OR `batesNumber` changes
  - Dependencies: `[isOpen, batesNumber]`

- **Lines 30-52: fetchDocument function**
  - Makes POST request to `/api/document` with `bates_number`
  - Sets `loading` to true before fetch
  - On success: updates `document` state
  - On failure: sets `error` state
  - Always sets `loading` to false when done

### 3. Backend Document Retrieval
**File: `backend/app/api/document.py`**

**Lines 37-41: Cache Check**
```python
cached = storage_service.get_from_cache(request.bates_number)
if cached:
    print(f"Serving from cache: {request.bates_number}")
    return DocumentResponse(**cached)
```

**Lines 44-58: Search for Document**
```python
results = searcher.search(request.bates_number, limit=1)
if not results:
    raise HTTPException(status_code=404, ...)
    
doc = results[0]
bates_number = doc['bates_number']
source_type = doc['source_type']
source_file = doc['source_file']
```

**CRITICAL ISSUE #1: Using Search Instead of Exact Match**
- The backend uses `searcher.search(request.bates_number, limit=1)` 
- This is a **hybrid semantic + BM25 search**, NOT an exact Bates number lookup!
- The search might return a **similar** document instead of the exact one

**Lines 62-96: Fetch Content Based on Source Type**
- OCR documents: Fetch from GCS or local filesystem
- TEXT documents: Fetch from GCP bucket

**Lines 98-100: Fetch Image**
```python
image_base64 = storage_service.fetch_from_gcp(bates_number, file_type="IMAGES")
```

**Lines 103-114: Cache the Result**
```python
document_data = {
    "bates_number": bates_number,  # This comes from search result!
    "content": text_content,
    "source_file": source_file,
    "source_type": source_type,
    "image_base64": image_base64,
    "has_image": image_base64 is not None
}
storage_service.add_to_cache(bates_number, document_data)
```

### 4. Cache Implementation
**File: `backend/app/services/storage.py`**
- **Line 14**: Simple in-memory dictionary cache
  ```python
  document_cache: Dict[str, Dict[str, Any]] = {}
  ```
- **Lines 405-415**: `get_from_cache` - Simple dict lookup
- **Lines 417-425**: `add_to_cache` - Simple dict assignment
- Cache is keyed by Bates number
- **No expiration or size limits**

## Root Cause Analysis

### Primary Issue: Using Search Instead of Exact Match

**In `backend/app/api/document.py` line 47:**
```python
results = searcher.search(request.bates_number, limit=1)
```

This is the **root cause** of the bug. Here's why:

1. **Search is Fuzzy**: The `searcher.search()` function performs hybrid semantic + BM25 search
2. **Not Exact**: When you search for "HOUSE_OVERSIGHT_022118", the search might return:
   - A document with a similar Bates number (e.g., "HOUSE_OVERSIGHT_022117")
   - A document with similar content
   - The closest match in the vector space, not necessarily the exact match

3. **Cache Poisoning**: Once the wrong document is fetched and cached:
   - The cache stores it under the **requested** Bates number
   - Future requests for that Bates number get the **wrong cached document**
   - The cache has no expiration, so the wrong document persists

### Example Scenario:
```
User clicks: HOUSE_OVERSIGHT_022118
Backend searches for: "HOUSE_OVERSIGHT_022118"
Search returns: HOUSE_OVERSIGHT_022873 (closest match in vector space)
Backend fetches: HOUSE_OVERSIGHT_022873 content and image
Backend caches: 
  cache["HOUSE_OVERSIGHT_022118"] = {document for 022873}
User sees: Document 022873 instead of 022118
```

### Secondary Issues:

**Issue #2: No Loading State Reset**
- In `DocumentPanel.tsx`, when clicking a new Bates number while panel is open:
  - Old document remains visible until new one loads
  - No visual indication that a new fetch is happening
  - Could be confusing if the wrong document loads quickly

**Issue #3: No Document State Clearing**
- When `fetchDocument` is called, the old `document` state is not cleared
- If the new fetch fails, the old document remains visible
- Should clear document state before fetching

**Issue #4: React State Batching**
- When `setSelectedBates` and `setDocumentPanelOpen(true)` are called together
- React batches these state updates
- The useEffect might see intermediate states
- However, this is likely not causing the main issue since the useEffect depends on both values

## What Should Happen Instead

The backend should use an **exact match** query against Qdrant:
1. Query Qdrant for documents where `payload.bates_number == request.bates_number`
2. Return 404 if not found
3. Do NOT use semantic search for document retrieval

## Cache Behavior Analysis

### Current Cache Flow:
1. **Request comes in** for Bates number X
2. **Cache miss** (first time)
3. **Search** for X (might return document Y due to fuzzy search)
4. **Fetch** document Y
5. **Cache** document Y under key X
6. **Subsequent requests** for X get cached document Y (wrong!)

### Expected Cache Flow:
1. **Request comes in** for Bates number X
2. **Cache miss** (first time)
3. **Exact lookup** for X in Qdrant
4. **Fetch** document X
5. **Cache** document X under key X
6. **Subsequent requests** for X get cached document X (correct!)

## Recommended Fixes

### Fix #1: Backend - Use Exact Match Instead of Search
**File: `backend/app/api/document.py`**
- Replace fuzzy search with exact Qdrant filter query
- Query: `filter = models.Filter(must=[models.FieldCondition(key="bates_number", match=models.MatchValue(value=request.bates_number))])`

### Fix #2: Frontend - Clear Old Document Before Fetching
**File: `components/DocumentPanel.tsx`**
- Set `document` to `null` when `fetchDocument` is called
- Show loading state immediately
- Prevents old document from showing while new one loads

### Fix #3: Backend - Add Cache Validation
- Optional: Add cache entry validation
- Verify cached `bates_number` matches requested `bates_number`
- Clear cache entry if mismatch detected

### Fix #4: Frontend - Debounce Rapid Clicks
- Optional: Prevent rapid clicking from queuing multiple requests
- Track in-flight request and cancel if new one comes in

## Files Involved

### Frontend:
- `components/ChatPanel.tsx` - Main state management
- `components/DocumentPanel.tsx` - Document viewer and fetch logic
- `components/AssistantMessage.tsx` - Renders messages with Bates citations
- `lib/utils.ts` - Formats Bates numbers as clickable elements
- `lib/api.ts` - API client functions

### Backend:
- `app/api/document.py` - Document retrieval endpoint **[MAIN BUG HERE]**
- `app/services/storage.py` - Caching and GCS fetching
- `app/services/search.py` - Hybrid search (being misused for exact lookup)
- `app/models/document.py` - Request/Response models

## Conclusion

The bug is caused by using **semantic search** for what should be an **exact Bates number lookup**. The search returns similar documents instead of exact matches, and these wrong documents get cached, perpetuating the problem.

The fix is straightforward: replace the search with an exact filter query in Qdrant.
