# Image Preprocessing Pipeline

This directory contains the pipeline used to extract text from scanned document images in the Epstein Files collection.

## Overview

The Epstein Files collection includes approximately 23,000+ scanned document images (JPG, TIF) that needed to be converted to searchable text. This preprocessing pipeline uses vision language models to perform OCR (Optical Character Recognition) and extract structured text from these images.

## Vision Model

**Model:** `nvidia/nemotron-nano-12b-v2-vl:free` (via OpenRouter)

This model was chosen for:
- High-quality OCR accuracy on legal documents
- Ability to preserve document formatting (tables, lists, headers)
- Free tier access via OpenRouter for large-scale processing
- Support for identifying people in photographs
- Recognition of redactions and document metadata

## Process

1. **Input:** Scanned document images from `extracted_data/Epstein Estate Documents - Seventh Production/IMAGES/`
2. **Encoding:** Images converted to base64 for API transmission
3. **Extraction:** Vision model processes each image with specialized prompt
4. **Output:** Clean markdown files saved to `images_extracted/` directory

## Key Features

### Extraction Prompt

The vision model is instructed to:
- Transcribe all visible text exactly as it appears
- Preserve formatting (tables, lists, headers)
- Identify people in photographs (within Epstein context)
- Note signatures and handwritten annotations
- Include metadata (dates, document IDs, Bates numbers)
- Mark redacted sections as `[redacted]`
- Avoid describing non-informative layout elements

### Concurrency & Scale

- **Concurrent requests:** 300 simultaneous API calls
- **Progress tracking:** SQLite database tracks completion status
- **Resumable:** Can restart after interruption
- **Total processed:** ~23,000 images

### Output Format

Each processed image produces a markdown file with:

```markdown
# Extracted from: IMAGES/001/HOUSE_OVERSIGHT_010001.jpg

**Source:** `IMAGES/001/HOUSE_OVERSIGHT_010001.jpg`
**Processed:** 2024-11-18T20:45:32.123456

---

[Extracted text content in clean markdown format]
```

## Files

- **`process_images.py`** - Main processing script with async concurrency
- Uses SQLite for progress tracking
- Produces markdown files in structured directories

## Statistics

From production run:
- Total images: 23,124
- Successfully processed: ~23,000+
- Failed: <100 (corrupted images)
- Processing time: ~6-8 hours
- Output size: ~2.5 GB markdown text

## Next Step

After preprocessing, these markdown files are fed into the embeddings pipeline for chunking, vectorization, and upload to Qdrant.
