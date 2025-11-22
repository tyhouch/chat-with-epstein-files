"""
Document retrieval endpoint
"""
from fastapi import APIRouter, HTTPException, Depends
from app.models.document import DocumentRequest, DocumentResponse
from app.services.storage import storage_service
from app.services.search import HybridSearcher
import qdrant_client.models as models

router = APIRouter()


async def get_hybrid_searcher():
    """Dependency to get hybrid searcher instance"""
    # This will be injected by the main app
    from main import hybrid_searcher
    return hybrid_searcher


@router.post("/api/document", response_model=DocumentResponse)
async def get_document(
    request: DocumentRequest,
    searcher: HybridSearcher = Depends(get_hybrid_searcher)
):
    """
    Retrieve a document by Bates number.

    Args:
        request: Document request with Bates number
        searcher: Hybrid searcher instance

    Returns:
        DocumentResponse with full document content and metadata

    Raises:
        HTTPException: If document is not found
    """
    # Check cache first
    cached = storage_service.get_from_cache(request.bates_number)
    if cached:
        # Validate cached document matches requested Bates number
        if cached.get('bates_number') == request.bates_number:
            print(f"Serving from cache: {request.bates_number}")
            return DocumentResponse(**cached)
        else:
            # Cache corruption detected - clear it
            print(f"Cache corruption detected! Requested {request.bates_number} but cached {cached.get('bates_number')}")
            print(f"  -> Clearing corrupted cache entry")
            storage_service.clear_from_cache(request.bates_number)

    # Not cached, fetch it
    print(f"Fetching document: {request.bates_number} (not in cache)")

    # Use exact match query instead of fuzzy search
    # This prevents returning similar documents instead of the exact one
    print(f"  -> Querying Qdrant for exact match: {request.bates_number}")

    results = searcher.client.scroll(
        collection_name=searcher.collection_name,
        scroll_filter=models.Filter(
            must=[
                models.FieldCondition(
                    key="bates_number",
                    match=models.MatchValue(value=request.bates_number)
                )
            ]
        ),
        limit=1,
        with_payload=True,
        with_vectors=False
    )

    # Extract results from scroll response
    points = results[0] if results else []

    if not points:
        raise HTTPException(
            status_code=404,
            detail=f"Document not found: {request.bates_number}"
        )

    # Get document metadata from payload
    doc = points[0].payload
    bates_number = doc['bates_number']
    source_type = doc['source_type']
    source_file = doc['source_file']

    # Validate that we got the exact document we requested
    if bates_number != request.bates_number:
        print(f"  WARNING: Requested {request.bates_number} but got {bates_number}")
        raise HTTPException(
            status_code=404,
            detail=f"Document not found: {request.bates_number}"
        )

    print(f"  -> Type: {source_type}")

    # Get text content based on source type
    if source_type == "ocr":
        # OCR documents: fetch from GCS or local
        print(f"  -> Fetching OCR document: {source_file}")

        # Try GCS first if configured
        text_content = None
        if storage_service.should_use_gcs():
            gcs_path = storage_service.parse_source_file_to_gcs_path(source_file)
            if gcs_path:
                print(f"  -> Trying GCS: {gcs_path}")
                text_content = storage_service.fetch_file_from_gcs(gcs_path, is_binary=False)

        # Fallback to local
        if not text_content:
            print(f"  -> Trying local: {source_file}")
            try:
                with open(source_file, 'r', encoding='utf-8', errors='replace') as f:
                    text_content = f.read()
            except Exception as e:
                print(f"  Failed to read: {e}")
                raise HTTPException(
                    status_code=404,
                    detail=f"OCR document not found: {source_file}"
                )
    else:
        # TEXT documents: fetch from GCP
        print(f"  -> Fetching from GCP TEXT bucket")
        text_content = storage_service.fetch_from_gcp(bates_number, file_type="TEXT")
        if not text_content:
            raise HTTPException(
                status_code=404,
                detail=f"Text file not found in GCP: {bates_number}"
            )

    # Fetch image from GCP (works for both OCR and TEXT)
    print(f"  -> Fetching image from GCP")
    image_base64 = storage_service.fetch_from_gcp(bates_number, file_type="IMAGES")

    print(f"  Document fetched successfully")

    # Cache it for next time
    document_data = {
        "bates_number": bates_number,
        "content": text_content,
        "source_file": source_file,
        "source_type": source_type,
        "image_base64": image_base64,
        "has_image": image_base64 is not None
    }
    storage_service.add_to_cache(bates_number, document_data)

    return DocumentResponse(**document_data)
