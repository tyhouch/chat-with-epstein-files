"""
Hybrid search service with dense and sparse vectors
"""
import sys
import os
from typing import List, Dict, Any
from qdrant_client import QdrantClient
import qdrant_client.models as models
from openai import OpenAI
from fastembed import SparseTextEmbedding
import time

# Add parent directories to path to import from embeddings/search modules
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))


class DenseEmbedder:
    """Generate dense semantic embeddings via OpenAI."""

    def __init__(self, api_key: str, model: str = "text-embedding-3-small"):
        self.client = OpenAI(api_key=api_key)
        self.model = model

    def embed(self, text: str, retry_count: int = 3) -> List[float]:
        """
        Generate embedding for a single text.

        Args:
            text: Text to embed
            retry_count: Number of retries on failure

        Returns:
            Embedding vector (1536 dimensions for text-embedding-3-small)
        """
        # Clean text (replace newlines as recommended by OpenAI)
        text = text.replace("\n", " ").strip()
        if len(text) < 1:
            text = "[empty]"  # Placeholder for empty text

        for attempt in range(retry_count):
            try:
                response = self.client.embeddings.create(
                    model=self.model,
                    input=text,
                    encoding_format="float"
                )

                return response.data[0].embedding

            except Exception as e:
                if attempt < retry_count - 1:
                    wait_time = (attempt + 1) * 2  # Exponential backoff
                    print(f"   Embedding failed (attempt {attempt + 1}/{retry_count}), retrying in {wait_time}s: {e}")
                    time.sleep(wait_time)
                else:
                    raise Exception(f"Failed to generate embedding after {retry_count} attempts: {e}")

    def embed_batch(self, texts: List[str], retry_count: int = 3) -> List[List[float]]:
        """
        Generate embeddings for multiple texts in a single API call.

        Args:
            texts: List of texts to embed
            retry_count: Number of retries on failure

        Returns:
            List of embedding vectors
        """
        # Clean and filter texts
        cleaned_texts = []
        for text in texts:
            cleaned = text.replace("\n", " ").strip()
            if len(cleaned) < 1:
                cleaned = "[empty]"  # Placeholder for empty chunks
            cleaned_texts.append(cleaned)

        for attempt in range(retry_count):
            try:
                response = self.client.embeddings.create(
                    model=self.model,
                    input=cleaned_texts,
                    encoding_format="float"
                )

                return [data.embedding for data in response.data]

            except Exception as e:
                if attempt < retry_count - 1:
                    wait_time = (attempt + 1) * 2
                    print(f"   Batch embedding failed (attempt {attempt + 1}/{retry_count}), retrying in {wait_time}s: {e}")
                    time.sleep(wait_time)
                else:
                    raise Exception(f"Failed to generate batch embeddings after {retry_count} attempts: {e}")


class BM25SparseVectorizer:
    """Generate BM25 sparse vectors using Qdrant's FastEmbed."""

    def __init__(self):
        print("Loading BM25 model...")
        self.model = SparseTextEmbedding(model_name="Qdrant/bm25")
        print("BM25 model loaded")

    def embed_documents(self, texts: List[str]) -> List[Dict[str, List]]:
        """
        Generate sparse vectors for documents.

        Args:
            texts: List of document texts

        Returns:
            List of sparse vectors with indices and values
        """
        embeddings = list(self.model.embed(texts))

        return [
            {
                'indices': emb.indices.tolist(),
                'values': emb.values.tolist()
            }
            for emb in embeddings
        ]

    def embed_query(self, text: str) -> Dict[str, List]:
        """
        Generate sparse vector for query.

        NOTE: Use query_embed() for queries, not embed()!
        This applies query-specific optimizations.

        Args:
            text: Query text

        Returns:
            Sparse vector with indices and values
        """
        embedding = next(self.model.query_embed(text))

        return {
            'indices': embedding.indices.tolist(),
            'values': embedding.values.tolist()
        }


class HybridSearcher:
    """Hybrid search combining dense and sparse vectors."""

    def __init__(self, client: QdrantClient, collection_name: str, dense_embedder: DenseEmbedder, bm25_vectorizer: BM25SparseVectorizer):
        self.client = client
        self.collection_name = collection_name
        self.dense_embedder = dense_embedder
        self.bm25_vectorizer = bm25_vectorizer

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Search with both dense and sparse vectors using RRF fusion.

        Args:
            query: Search query
            limit: Number of results to return

        Returns:
            List of search results with scores and payloads
        """
        # Generate query vectors
        dense_start = time.time()
        dense_query = self.dense_embedder.embed(query)
        dense_time = time.time() - dense_start
        print(f"    ⏱️  Dense embedding: {dense_time:.3f}s")

        sparse_start = time.time()
        sparse_query = self.bm25_vectorizer.embed_query(query)
        sparse_time = time.time() - sparse_start
        print(f"    ⏱️  Sparse embedding: {sparse_time:.3f}s")

        # Hybrid search with RRF fusion
        qdrant_start = time.time()
        results = self.client.query_points(
            collection_name=self.collection_name,
            prefetch=[
                # Semantic search
                models.Prefetch(
                    using="dense",
                    query=dense_query,
                    limit=100
                ),
                # Keyword search (BM25)
                models.Prefetch(
                    using="sparse",
                    query=models.SparseVector(
                        indices=sparse_query['indices'],
                        values=sparse_query['values']
                    ),
                    limit=100
                )
            ],
            query=models.FusionQuery(
                fusion=models.Fusion.RRF  # Reciprocal Rank Fusion
            ),
            limit=limit
        )
        qdrant_time = time.time() - qdrant_start
        print(f"    ⏱️  Qdrant query: {qdrant_time:.3f}s")

        # Format results
        formatting_start = time.time()
        formatted = []
        for point in results.points:
            formatted.append({
                'id': point.id,
                'score': point.score,
                'text': point.payload.get('text', ''),
                'source_file': point.payload.get('source_file', ''),
                'source_type': point.payload.get('source_type', ''),
                'bates_number': point.payload.get('bates_number', ''),
                'chunk_index': point.payload.get('chunk_index', 0),
                'total_chunks': point.payload.get('total_chunks', 1)
            })

        formatting_time = time.time() - formatting_start
        print(f"    ⏱️  Result formatting: {formatting_time:.3f}s")

        return formatted
