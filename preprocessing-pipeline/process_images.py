import asyncio
import os
import sqlite3
import base64
from pathlib import Path
from datetime import datetime
from openai import AsyncOpenAI
from dotenv import load_dotenv
import logging

# Load environment variables
load_dotenv()

# Configuration
API_KEY = os.getenv("OPENROUTER_API_KEY")
BASE_DIR = Path(__file__).parent.parent
IMAGES_DIR = BASE_DIR / "extracted_data" / "Epstein Estate Documents - Seventh Production" / "IMAGES"
OUTPUT_DIR = BASE_DIR / "images_extracted"
PROGRESS_DB = BASE_DIR / "preprocessing" / "progress.db"
LOG_FILE = BASE_DIR / "preprocessing" / "processing.log"
CONCURRENT_REQUESTS = 300
MODEL = "nvidia/nemotron-nano-12b-v2-vl:free"

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Initialize async OpenAI client
client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=API_KEY,
)

# Vision extraction prompt
EXTRACTION_PROMPT = """Extract all text from this document image. This is from the Jeffrey Epstein document collection.

Instructions:
- Transcribe all visible text exactly as it appears
- Preserve formatting like tables, lists, headers
- If there are photographs of people, describe who they are (if you can identify them given the Jeffrey Epstein context)
- Note any signatures or handwritten annotations
- Include any metadata visible (dates, document IDs, page numbers, Bates numbers)
- When you see redacted/blacked out sections, insert [redacted] where the redaction appears
- DO NOT describe document layout, formatting, or non-informative visual elements (like "spine visible", "no charts present", etc.)

Format your response in clean markdown suitable for text embedding."""


def init_database():
    """Initialize SQLite database for progress tracking"""
    conn = sqlite3.connect(PROGRESS_DB)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS processing_status (
            file_path TEXT PRIMARY KEY,
            status TEXT,
            error_message TEXT,
            started_at TEXT,
            completed_at TEXT
        )
    ''')

    conn.commit()
    conn.close()
    logger.info("Database initialized")


def get_all_image_files():
    """Get list of all image files in IMAGES directory"""
    image_files = []

    for subdir in sorted(IMAGES_DIR.iterdir()):
        if subdir.is_dir():
            for img_file in sorted(subdir.glob("*")):
                if img_file.suffix.lower() in ['.jpg', '.jpeg', '.tif', '.tiff']:
                    # Store relative path from IMAGES dir
                    rel_path = img_file.relative_to(IMAGES_DIR)
                    image_files.append(str(rel_path))

    logger.info(f"Found {len(image_files)} image files")
    return image_files


def get_pending_files():
    """Get list of files that haven't been processed yet"""
    conn = sqlite3.connect(PROGRESS_DB)
    cursor = conn.cursor()

    # Get all image files
    all_files = get_all_image_files()

    # Get completed files
    cursor.execute("SELECT file_path FROM processing_status WHERE status = 'completed'")
    completed = {row[0] for row in cursor.fetchall()}

    conn.close()

    # Return files not yet completed
    pending = [f for f in all_files if f not in completed]
    logger.info(f"Pending files: {len(pending)}, Completed: {len(completed)}")

    return pending


def mark_processing(file_path):
    """Mark a file as being processed"""
    conn = sqlite3.connect(PROGRESS_DB)
    cursor = conn.cursor()

    cursor.execute('''
        INSERT OR REPLACE INTO processing_status
        (file_path, status, started_at)
        VALUES (?, 'processing', ?)
    ''', (file_path, datetime.now().isoformat()))

    conn.commit()
    conn.close()


def mark_completed(file_path):
    """Mark a file as completed"""
    conn = sqlite3.connect(PROGRESS_DB)
    cursor = conn.cursor()

    cursor.execute('''
        UPDATE processing_status
        SET status = 'completed', completed_at = ?
        WHERE file_path = ?
    ''', (datetime.now().isoformat(), file_path))

    conn.commit()
    conn.close()


def mark_failed(file_path, error_message):
    """Mark a file as failed with error message"""
    conn = sqlite3.connect(PROGRESS_DB)
    cursor = conn.cursor()

    cursor.execute('''
        INSERT OR REPLACE INTO processing_status
        (file_path, status, error_message, completed_at)
        VALUES (?, 'failed', ?, ?)
    ''', (file_path, error_message, datetime.now().isoformat()))

    conn.commit()
    conn.close()


def encode_image_to_base64(image_path):
    """Encode image file to base64 data URL"""
    with open(image_path, 'rb') as image_file:
        image_data = base64.b64encode(image_file.read()).decode('utf-8')

    # Determine MIME type
    suffix = image_path.suffix.lower()
    mime_type = 'image/jpeg' if suffix in ['.jpg', '.jpeg'] else 'image/tiff'

    return f"data:{mime_type};base64,{image_data}"


async def process_single_image(file_path: str, semaphore: asyncio.Semaphore):
    """Process a single image file"""
    async with semaphore:
        try:
            # Mark as processing
            mark_processing(file_path)

            # Full path to image
            image_full_path = IMAGES_DIR / file_path

            # Encode image to base64
            image_data_url = encode_image_to_base64(image_full_path)

            logger.info(f"Processing: {file_path}")

            # Send to vision model
            completion = await client.chat.completions.create(
                extra_headers={
                    "HTTP-Referer": "https://localhost",
                    "X-Title": "Epstein Files Processor",
                },
                extra_body={},
                model=MODEL,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": EXTRACTION_PROMPT
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": image_data_url
                                }
                            }
                        ]
                    }
                ]
            )

            # Get response
            extracted_text = completion.choices[0].message.content

            # Create output directory structure
            output_file_path = OUTPUT_DIR / file_path
            output_file_path = output_file_path.with_suffix('.md')
            output_file_path = output_file_path.with_name(output_file_path.stem + '_extracted.md')

            output_file_path.parent.mkdir(parents=True, exist_ok=True)

            # Write markdown file
            with open(output_file_path, 'w', encoding='utf-8') as f:
                f.write(f"# Extracted from: {file_path}\n\n")
                f.write(f"**Source:** `{file_path}`\n")
                f.write(f"**Processed:** {datetime.now().isoformat()}\n\n")
                f.write("---\n\n")
                f.write(extracted_text)

            # Mark as completed
            mark_completed(file_path)
            logger.info(f"✓ Completed: {file_path}")

        except Exception as e:
            error_msg = str(e)
            mark_failed(file_path, error_msg)
            logger.error(f"✗ Failed: {file_path} - {error_msg}")


async def process_all_images():
    """Process all pending images with concurrent requests"""
    # Initialize database
    init_database()

    # Get pending files
    pending_files = get_pending_files()

    if not pending_files:
        logger.info("No pending files to process!")
        return

    logger.info(f"Starting processing of {len(pending_files)} files with {CONCURRENT_REQUESTS} concurrent requests")

    # Create semaphore to limit concurrent requests
    semaphore = asyncio.Semaphore(CONCURRENT_REQUESTS)

    # Create tasks for all pending files
    tasks = [process_single_image(file_path, semaphore) for file_path in pending_files]

    # Process all tasks
    await asyncio.gather(*tasks)

    logger.info("Processing complete!")


def get_statistics():
    """Get processing statistics"""
    conn = sqlite3.connect(PROGRESS_DB)
    cursor = conn.cursor()

    cursor.execute("SELECT status, COUNT(*) FROM processing_status GROUP BY status")
    stats = dict(cursor.fetchall())

    total_files = len(get_all_image_files())

    conn.close()

    return {
        'total': total_files,
        'completed': stats.get('completed', 0),
        'failed': stats.get('failed', 0),
        'pending': total_files - stats.get('completed', 0) - stats.get('failed', 0)
    }


if __name__ == "__main__":
    # Initialize database first
    init_database()

    # Print current statistics
    logger.info("Current Statistics:")
    stats = get_statistics()
    logger.info(f"  Total files: {stats['total']}")
    logger.info(f"  Completed: {stats['completed']}")
    logger.info(f"  Failed: {stats['failed']}")
    logger.info(f"  Pending: {stats['pending']}")

    # Run processing
    asyncio.run(process_all_images())

    # Print final statistics
    logger.info("\nFinal Statistics:")
    stats = get_statistics()
    logger.info(f"  Total files: {stats['total']}")
    logger.info(f"  Completed: {stats['completed']}")
    logger.info(f"  Failed: {stats['failed']}")
    logger.info(f"  Pending: {stats['pending']}")
