"""
GCP Storage service for document and image retrieval
"""
import os
import subprocess
import tempfile
import base64
import threading
from typing import Optional, Dict, Any
from app.config import settings


# In-memory document cache (keyed by Bates number)
document_cache: Dict[str, Dict[str, Any]] = {}


class StorageService:
    """Service for fetching documents and images from GCP and local storage"""

    def __init__(self):
        self.bucket_name = settings.gcp_bucket_name
        self.base_dir = settings.base_dir

    def should_use_gcs(self) -> bool:
        """
        Check if we should use GCS (deployed) vs local (dev).

        Returns:
            True if we should fetch from GCS, False for local filesystem
        """
        return not self.base_dir or not os.path.exists(self.base_dir)

    def parse_source_file_to_gcs_path(self, source_file: str) -> Optional[str]:
        """
        Convert a local filesystem path to a GCS path.

        Handles paths from Qdrant database which may be:
        - /Users/tylerhouchin/.../TEXT/001/HOUSE_OVERSIGHT_016696.txt
        - /Users/tylerhouchin/.../images_extracted/004/HOUSE_OVERSIGHT_017517_extracted.md

        Args:
            source_file: Path from Qdrant database

        Returns:
            GCS path like gs://bucket/TEXT/001/file.txt or None if can't parse
        """
        try:
            # Handle TEXT files
            if "/TEXT/" in source_file:
                # Extract folder and filename from path like .../TEXT/001/HOUSE_OVERSIGHT_016696.txt
                parts = source_file.split("/TEXT/")
                if len(parts) == 2:
                    relative_path = parts[1]  # e.g., "001/HOUSE_OVERSIGHT_016696.txt"
                    return f"gs://{self.bucket_name}/TEXT/{relative_path}"

            # Handle OCR files (images_extracted)
            elif "images_extracted/" in source_file:
                # Extract folder and filename from path like .../images_extracted/004/HOUSE_OVERSIGHT_017517_extracted.md
                parts = source_file.split("images_extracted/")
                if len(parts) == 2:
                    relative_path = parts[1]  # e.g., "004/HOUSE_OVERSIGHT_017517_extracted.md"
                    return f"gs://{self.bucket_name}/processed/images_extracted/{relative_path}"

            # Handle NATIVES files
            elif "/NATIVES/" in source_file:
                parts = source_file.split("/NATIVES/")
                if len(parts) == 2:
                    relative_path = parts[1]
                    return f"gs://{self.bucket_name}/NATIVES/{relative_path}"

            # If it doesn't match any pattern, return None
            print(f"Warning: Could not parse source_file to GCS path: {source_file}")
            return None

        except Exception as e:
            print(f"Error parsing source_file to GCS path: {e}")
            return None

    def fetch_file_from_gcs(self, gcs_path: str, is_binary: bool = False) -> Optional[str]:
        """
        Fetch a file from GCS using gsutil.

        Args:
            gcs_path: Full GCS path like gs://bucket/path/to/file.txt
            is_binary: If True, return base64 encoded string

        Returns:
            File content as string (or base64 if binary), or None if failed
        """
        try:
            # Determine file extension for temp file
            if gcs_path.endswith('.txt') or gcs_path.endswith('.md'):
                extension = '.txt'
            elif gcs_path.endswith('.jpg') or gcs_path.endswith('.jpeg'):
                extension = '.jpg'
            elif gcs_path.endswith('.xls') or gcs_path.endswith('.xlsx'):
                extension = '.xlsx'
            else:
                extension = '.tmp'

            # Create temp file
            with tempfile.NamedTemporaryFile(suffix=extension, delete=False) as tmp:
                tmp_path = tmp.name

            # Download from GCP (disable parallel_process_count for MacOS compatibility)
            result = subprocess.run(
                ["gsutil", "-m", "-o", "GSUtil:parallel_process_count=1", "cp", gcs_path, tmp_path],
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                print(f"Failed to fetch {gcs_path}: {result.stderr}")
                return None

            # Read the file
            if is_binary:
                with open(tmp_path, 'rb') as f:
                    content = base64.b64encode(f.read()).decode('utf-8')
            else:
                with open(tmp_path, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()

            # Clean up
            os.unlink(tmp_path)

            return content

        except Exception as e:
            print(f"Error fetching from GCS: {e}")
            return None

    def get_gcp_folder_from_bates(self, bates_number: str) -> str:
        """
        Determine the GCP folder from a Bates number.

        Example: HOUSE_OVERSIGHT_010477 -> 001
                 HOUSE_OVERSIGHT_012477 -> 002

        Args:
            bates_number: The Bates number

        Returns:
            Folder number as string (e.g., "001")
        """
        # Extract the numeric part
        parts = bates_number.split('_')
        if len(parts) >= 3:
            number = int(parts[2])
            # Determine folder based on ranges (each folder has ~2000 files)
            folder_num = ((number - 10000) // 2000) + 1
            return f"{folder_num:03d}"
        return "001"

    def fetch_from_gcp(self, bates_number: str, file_type: str = "TEXT") -> Optional[str]:
        """
        Fetch a file from GCP bucket.

        Args:
            bates_number: The Bates number (e.g., HOUSE_OVERSIGHT_010477)
            file_type: Either "TEXT" or "IMAGES"

        Returns:
            File content as string (or base64 for images), or None if not found
        """
        try:
            folder = self.get_gcp_folder_from_bates(bates_number)

            if file_type == "TEXT":
                gcp_path = f"gs://{self.bucket_name}/TEXT/{folder}/{bates_number}.txt"
                extension = ".txt"
            else:  # IMAGES
                gcp_path = f"gs://{self.bucket_name}/IMAGES/{folder}/{bates_number}.jpg"
                extension = ".jpg"

            # Create temp file
            with tempfile.NamedTemporaryFile(suffix=extension, delete=False) as tmp:
                tmp_path = tmp.name

            # Download from GCP (disable parallel_process_count for MacOS compatibility)
            result = subprocess.run(
                ["gsutil", "-m", "-o", "GSUtil:parallel_process_count=1", "cp", gcp_path, tmp_path],
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                print(f"Failed to fetch {gcp_path}: {result.stderr}")
                return None

            # Read the file
            if file_type == "TEXT":
                with open(tmp_path, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
            else:  # IMAGES - return base64
                with open(tmp_path, 'rb') as f:
                    content = base64.b64encode(f.read()).decode('utf-8')

            # Clean up
            os.unlink(tmp_path)

            return content

        except Exception as e:
            print(f"Error fetching from GCP: {e}")
            return None

    def extract_bates_from_path(self, source_file: str) -> str:
        """
        Extract Bates number from source file path.

        Args:
            source_file: Path like /path/to/HOUSE_OVERSIGHT_022028_extracted.md

        Returns:
            Bates number like HOUSE_OVERSIGHT_022028
        """
        # Get filename from path
        filename = os.path.basename(source_file)

        # Remove extensions
        bates = filename.replace('_extracted.md', '').replace('.txt', '').replace('.md', '')

        return bates

    def get_full_document(self, source_file: str, max_chars: int = 10000) -> Dict[str, Any]:
        """
        Retrieve the full text of a specific document from cache, GCS, or local storage.

        Args:
            source_file: Path to the source file
            max_chars: Maximum characters to read

        Returns:
            Dictionary with document content and metadata
        """
        print(f"Fetching: {source_file}")

        try:
            # Extract Bates number and check cache first
            bates_number = self.extract_bates_from_path(source_file)
            cached = document_cache.get(bates_number)

            if cached:
                print(f"  ✓ Retrieved from cache: {bates_number}")
                content = cached['content']

                # Truncate if needed
                was_truncated = len(content) > max_chars
                if was_truncated:
                    content = content[:max_chars]

                return {
                    "source_file": source_file,
                    "full_text": content,
                    "char_count": len(content),
                    "truncated": was_truncated,
                    "cached": True,
                    "has_image": cached.get('has_image', False),
                    "image_base64": cached.get('image_base64'),
                    "message": f"Retrieved {len(content):,} characters from cache" + (" (truncated)" if was_truncated else "")
                }

            # Not in cache - fetch from GCS or local
            content = None

            # Try GCS first if we should use it
            if self.should_use_gcs():
                gcs_path = self.parse_source_file_to_gcs_path(source_file)
                if gcs_path:
                    print(f"  -> Fetching from GCS: {gcs_path}")
                    content = self.fetch_file_from_gcs(gcs_path, is_binary=False)

                    if not content:
                        print(f"  -> GCS fetch failed, will try local fallback")

            # Fallback to local filesystem (for development)
            if content is None and self.base_dir:
                print(f"  -> Trying local filesystem")
                if source_file.startswith("images_extracted/") or source_file.startswith("/Users/"):
                    full_path = source_file
                else:
                    full_path = f"{self.base_dir}/extracted_data/Epstein Estate Documents - Seventh Production/{source_file}"

                if os.path.exists(full_path):
                    with open(full_path, 'r', encoding='utf-8', errors='replace') as f:
                        content = f.read()
                else:
                    print(f"  -> Local file not found: {full_path}")

            if content is None:
                raise Exception("Could not fetch document from GCS or local filesystem")

            # Truncate if needed
            was_truncated = len(content) > max_chars
            if was_truncated:
                content = content[:max_chars]

            return {
                "source_file": source_file,
                "full_text": content,
                "char_count": len(content),
                "truncated": was_truncated,
                "cached": False,
                "message": f"Retrieved {len(content):,} characters" + (" (truncated)" if was_truncated else "")
            }
        except Exception as e:
            return {
                "source_file": source_file,
                "error": str(e),
                "full_text": None
            }

    def prefetch_document(self, bates_number: str, source_type: str, source_file: str) -> None:
        """
        Prefetch a document and store in cache.

        Args:
            bates_number: The Bates number
            source_type: Source type (ocr or text)
            source_file: Path to source file
        """
        if bates_number in document_cache:
            return  # Already cached

        try:
            print(f"  Prefetching: {bates_number}")

            # Get text content - use parse_source_file_to_gcs_path for correct folder
            text_content = None

            if self.should_use_gcs():
                gcs_path = self.parse_source_file_to_gcs_path(source_file)
                if gcs_path:
                    text_content = self.fetch_file_from_gcs(gcs_path, is_binary=False)

            # Fallback to local for development
            if text_content is None and self.base_dir and os.path.exists(source_file):
                with open(source_file, 'r', encoding='utf-8', errors='replace') as f:
                    text_content = f.read()

            if not text_content:
                print(f"  Could not fetch content for {bates_number}")
                return

            # Try to fetch associated image (if exists)
            # Note: Images may not exist for all documents, so don't fail if missing
            image_base64 = None
            if self.should_use_gcs():
                # Extract folder from source_file path to construct correct image path
                folder = None

                # For OCR files: images_extracted/006/FILE_extracted.md -> IMAGES/006/FILE.jpg
                if "images_extracted/" in source_file:
                    parts = source_file.split("images_extracted/")
                    if len(parts) == 2:
                        # Extract folder like "006" from "006/HOUSE_OVERSIGHT_022028_extracted.md"
                        folder_and_file = parts[1].split("/")
                        if len(folder_and_file) >= 2:
                            folder = folder_and_file[0]

                # For TEXT files: TEXT/001/FILE.txt -> IMAGES/001/FILE.jpg
                elif "/TEXT/" in source_file:
                    parts = source_file.split("/TEXT/")
                    if len(parts) == 2:
                        # Extract folder like "001" from "001/HOUSE_OVERSIGHT_016696.txt"
                        folder_and_file = parts[1].split("/")
                        if len(folder_and_file) >= 2:
                            folder = folder_and_file[0]

                # Fetch image if we found a folder
                if folder:
                    image_gcs_path = f"gs://{self.bucket_name}/IMAGES/{folder}/{bates_number}.jpg"
                    image_base64 = self.fetch_file_from_gcs(image_gcs_path, is_binary=True)

            # Cache it
            document_cache[bates_number] = {
                "bates_number": bates_number,
                "content": text_content,
                "source_file": source_file,
                "source_type": source_type,
                "image_base64": image_base64,
                "has_image": image_base64 is not None
            }

            print(f"  Cached: {bates_number}")

        except Exception as e:
            print(f"  Prefetch failed for {bates_number}: {e}")

    def prefetch_documents_async(self, documents: list) -> None:
        """
        Prefetch multiple documents in background threads.

        Args:
            documents: List of tuples (bates_number, source_type, source_file)
        """
        for bates_number, source_type, source_file in documents:
            threading.Thread(
                target=self.prefetch_document,
                args=(bates_number, source_type, source_file),
                daemon=True
            ).start()

    def get_from_cache(self, bates_number: str) -> Optional[Dict[str, Any]]:
        """
        Get document from cache.

        Args:
            bates_number: The Bates number

        Returns:
            Cached document data or None
        """
        return document_cache.get(bates_number)

    def add_to_cache(self, bates_number: str, data: Dict[str, Any]) -> None:
        """
        Add document to cache.

        Args:
            bates_number: The Bates number
            data: Document data to cache
        """
        document_cache[bates_number] = data

    def clear_from_cache(self, bates_number: str) -> None:
        """
        Remove document from cache.

        Args:
            bates_number: The Bates number
        """
        if bates_number in document_cache:
            del document_cache[bates_number]


# Global storage service instance
storage_service = StorageService()
