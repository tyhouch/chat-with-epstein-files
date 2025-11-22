#!/usr/bin/env python3
"""
Upload Pipeline for Epstein Files V2
Processes files, generates dual vectors, uploads to Qdrant.
"""
import os
import sys
import argparse
import pickle
import hashlib
import json
from pathlib import Path
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, SparseVectorParams,
    PointStruct, SparseVector, Modifier
)

# Add current directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from preprocessing.clean_text import clean_text, is_junk_file
from chunking.chunker import chunk_text
from embeddings.dense_embedder import DenseEmbedder
from embeddings.bm25_vectorizer import BM25SparseVectorizer


def string_to_point_id(text: str) -> int:
    """Convert string to deterministic unsigned integer for Qdrant point ID."""
    # Use MD5 hash and take first 8 bytes as unsigned integer
    hash_bytes = hashlib.md5(text.encode()).digest()[:8]
    return int.from_bytes(hash_bytes, byteorder='big') & 0x7FFFFFFFFFFFFFFF  # Keep positive


def load_progress(progress_file: str) -> set:
    """Load set of already-processed bates numbers."""
    if os.path.exists(progress_file):
        with open(progress_file, 'r') as f:
            return set(json.load(f))
    return set()


def save_progress(progress_file: str, processed_bates: set):
    """Save set of processed bates numbers."""
    with open(progress_file, 'w') as f:
        json.dump(list(processed_bates), f, indent=2)


def create_collection(client: QdrantClient):
    """Create Qdrant collection with hybrid vectors."""
    print("\n" + "=" * 80)
    print("CREATING QDRANT COLLECTION")
    print("=" * 80)

    # Delete if exists
    try:
        client.delete_collection(config.COLLECTION_NAME)
        print(f"✓ Deleted existing collection: {config.COLLECTION_NAME}")
    except:
        pass

    # Create new collection
    client.create_collection(
        collection_name=config.COLLECTION_NAME,
        vectors_config={
            "dense": VectorParams(
                size=config.EMBEDDING_DIMENSIONS,
                distance=Distance.COSINE
            )
        },
        sparse_vectors_config={
            "sparse": SparseVectorParams(
                modifier=Modifier.IDF  # CRITICAL: Qdrant computes IDF automatically
            )
        }
    )

    print(f"✓ Created collection: {config.COLLECTION_NAME}")
    print(f"  - Dense vectors: {config.EMBEDDING_DIMENSIONS}-dim COSINE")
    print(f"  - Sparse vectors: BM25 with IDF modifier")


def get_all_source_files(test_mode=False):
    """Get all source files to process."""
    all_files = []

    # TEXT files
    for root, dirs, files in os.walk(config.TEXT_DIR):
        for file in files:
            if file.endswith('.txt') and not file.startswith('.'):
                all_files.append({
                    'path': os.path.join(root, file),
                    'type': 'text',
                    'bates': file.replace('.txt', '')
                })

    # OCR files
    for root, dirs, files in os.walk(config.IMAGES_DIR):
        for file in files:
            if file.endswith('_extracted.md') and not file.startswith('.'):
                all_files.append({
                    'path': os.path.join(root, file),
                    'type': 'ocr',
                    'bates': file.replace('_extracted.md', '')
                })

    # Limit for test mode
    if test_mode:
        all_files = all_files[:config.TEST_MODE_FILE_LIMIT]

    return all_files


def process_file(file_info):
    """
    Process a single file: read, clean, chunk.

    Returns:
        List of chunk data (text + metadata), or None if file is junk
    """
    try:
        # Read file
        with open(file_info['path'], 'r', encoding='utf-8', errors='ignore') as f:
            text = f.read()

        # Clean text
        cleaned_text = clean_text(text)

        # Check if junk
        if is_junk_file(cleaned_text):
            return None, "junk_file"

        # Chunk
        chunks = chunk_text(cleaned_text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)

        # Return chunk data (no embedding yet)
        chunk_data = []
        for i, chunk in enumerate(chunks):
            string_id = f"{file_info['bates']}_chunk_{i}"
            chunk_data.append({
                'text': chunk['text'],
                'string_id': string_id,
                'point_id': string_to_point_id(string_id),
                'metadata': {
                    'source_file': file_info['path'],
                    'source_type': file_info['type'],
                    'bates_number': file_info['bates'],
                    'chunk_index': chunk['chunk_index'],
                    'total_chunks': chunk['total_chunks'],
                    'point_string_id': string_id
                }
            })

        return chunk_data, None

    except Exception as e:
        return None, f"error: {str(e)}"


def upload_batch(client, batch):
    """Upload a batch of points to Qdrant."""
    qdrant_points = []

    for point in batch:
        qdrant_points.append(
            PointStruct(
                id=point['id'],
                vector={
                    "dense": point['dense_vector'],
                    "sparse": SparseVector(
                        indices=point['sparse_vector']['indices'],
                        values=point['sparse_vector']['values']
                    )
                },
                payload=point['payload']
            )
        )

    client.upsert(
        collection_name=config.COLLECTION_NAME,
        points=qdrant_points
    )


def main():
    parser = argparse.ArgumentParser(description="Upload Epstein Files V2 to Qdrant")
    parser.add_argument('--test', action='store_true', help='Test mode: process only 100 files')
    parser.add_argument('--recreate', action='store_true', help='Recreate collection from scratch')
    parser.add_argument('--resume', action='store_true', help='Resume from previous run')
    args = parser.parse_args()

    # Progress tracking
    progress_file = os.path.join(config.CACHE_DIR, "upload_progress.json")
    os.makedirs(config.CACHE_DIR, exist_ok=True)

    print("\n" + "=" * 80)
    print("EPSTEIN FILES V2 - UPLOAD PIPELINE")
    print("=" * 80)
    print(f"Mode: {'TEST (100 files)' if args.test else 'FULL'}")
    print(f"Resume: {'YES' if args.resume else 'NO'}")
    print(f"Qdrant: {config.QDRANT_URL}")
    print(f"Collection: {config.COLLECTION_NAME}")
    print("=" * 80)

    # Connect to Qdrant
    print("\n[1/6] Connecting to Qdrant...")
    client = QdrantClient(url=config.QDRANT_URL, timeout=120)
    print("✓ Connected")

    # Create collection if needed
    if args.recreate:
        create_collection(client)
        # Clear progress on recreate
        if os.path.exists(progress_file):
            os.remove(progress_file)
        processed_bates = set()
    else:
        print("\n[2/6] Using existing collection")
        # Load progress if resuming
        if args.resume:
            processed_bates = load_progress(progress_file)
            print(f"✓ Loaded progress: {len(processed_bates)} files already processed")
        else:
            processed_bates = set()

    # Initialize embedders
    print("\n[3/6] Initializing embedders...")
    dense_embedder = DenseEmbedder(
        api_key=config.OPENAI_API_KEY,
        model=config.EMBEDDING_MODEL
    )
    bm25_vectorizer = BM25SparseVectorizer()
    print("✓ Embedders ready")

    # Get source files
    print("\n[4/6] Scanning source files...")
    all_source_files = get_all_source_files(test_mode=args.test)

    # Filter out already-processed files if resuming
    if args.resume and processed_bates:
        source_files = [f for f in all_source_files if f['bates'] not in processed_bates]
        print(f"✓ Found {len(all_source_files)} total files, {len(source_files)} remaining to process")
    else:
        source_files = all_source_files
        print(f"✓ Found {len(source_files)} files to process")

    # PHASE 1: Preprocess and chunk all files
    print("\n[5/7] Preprocessing and chunking all files...")
    print("=" * 80)

    stats = {
        'processed': 0,
        'chunks_created': 0,
        'junk_files': 0,
        'errors': 0
    }

    all_chunks = []
    file_to_bates = {}  # Map chunks to their source files

    for file_info in tqdm(source_files, desc="Chunking files"):
        chunks, error = process_file(file_info)

        if error == "junk_file":
            stats['junk_files'] += 1
            processed_bates.add(file_info['bates'])
            continue
        elif error:
            stats['errors'] += 1
            tqdm.write(f"✗ Error processing {file_info['bates']}: {error}")
            continue

        stats['processed'] += 1
        stats['chunks_created'] += len(chunks)

        # Track which chunks belong to which file
        start_idx = len(all_chunks)
        all_chunks.extend(chunks)
        for i in range(start_idx, len(all_chunks)):
            file_to_bates[i] = file_info['bates']

    print(f"\n✓ Preprocessed {stats['processed']} files → {stats['chunks_created']} chunks")
    print(f"  Junk files skipped: {stats['junk_files']}")
    print(f"  Errors: {stats['errors']}")

    # PHASE 2: Batch embed all chunks (with concurrent API calls)
    print(f"\n[6/7] Embedding {len(all_chunks)} chunks with {config.CONCURRENT_WORKERS} concurrent workers...")
    print("=" * 80)

    def embed_batch_task(batch_idx, batch):
        """Embed a batch of chunks (for concurrent execution)."""
        chunk_texts = [c['text'] for c in batch]
        dense_vectors = dense_embedder.embed_batch(chunk_texts)
        sparse_vectors = bm25_vectorizer.embed_documents(chunk_texts)
        return batch_idx, dense_vectors, sparse_vectors

    # Prepare all batches
    batches = []
    for i in range(0, len(all_chunks), config.CHUNK_BATCH_SIZE):
        batch = all_chunks[i:i + config.CHUNK_BATCH_SIZE]
        batches.append((i, batch))

    # Submit all batches to thread pool
    with ThreadPoolExecutor(max_workers=config.CONCURRENT_WORKERS) as executor:
        # Submit all tasks
        futures = {
            executor.submit(embed_batch_task, batch_idx, batch): batch_idx
            for batch_idx, batch in batches
        }

        # Process results as they complete (with progress bar)
        results = {}
        for future in tqdm(as_completed(futures), total=len(futures), desc="Embedding batches"):
            batch_idx, dense_vectors, sparse_vectors = future.result()
            results[batch_idx] = (dense_vectors, sparse_vectors)

    # Store embeddings with chunks in correct order
    for batch_idx, batch in batches:
        dense_vectors, sparse_vectors = results[batch_idx]
        for j, chunk_data in enumerate(batch):
            chunk_data['dense_vector'] = dense_vectors[j]
            chunk_data['sparse_vector'] = sparse_vectors[j]

    print(f"✓ Embedded all {len(all_chunks)} chunks")

    # PHASE 3: Upload to Qdrant
    print(f"\n[7/7] Uploading to Qdrant in batches of {config.BATCH_SIZE}...")
    print("=" * 80)

    for i in tqdm(range(0, len(all_chunks), config.BATCH_SIZE), desc="Uploading batches"):
        batch = all_chunks[i:i + config.BATCH_SIZE]

        points = []
        batch_bates = set()

        for chunk_data in batch:
            points.append({
                'id': chunk_data['point_id'],
                'dense_vector': chunk_data['dense_vector'],
                'sparse_vector': chunk_data['sparse_vector'],
                'payload': {
                    'text': chunk_data['text'],
                    **chunk_data['metadata']
                }
            })
            # Track which files are in this upload batch
            chunk_idx = all_chunks.index(chunk_data)
            if chunk_idx in file_to_bates:
                batch_bates.add(file_to_bates[chunk_idx])

        # Upload batch
        upload_batch(client, points)

        # Mark files as processed
        processed_bates.update(batch_bates)
        save_progress(progress_file, processed_bates)

    print(f"✓ Uploaded all {len(all_chunks)} chunks")

    # Final stats
    print("\n" + "=" * 80)
    print("UPLOAD COMPLETE")
    print("=" * 80)
    print(f"Files processed: {stats['processed']:,}")
    print(f"Chunks created: {stats['chunks_created']:,}")
    print(f"Junk files skipped: {stats['junk_files']:,}")
    print(f"Errors: {stats['errors']:,}")
    print("=" * 80)

    # Verify collection
    print("\n[6/6] Verifying collection...")
    collection_info = client.get_collection(config.COLLECTION_NAME)
    print(f"✓ Collection has {collection_info.points_count:,} vectors")


if __name__ == "__main__":
    main()
