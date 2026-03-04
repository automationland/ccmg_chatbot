"""Main script for processing and ingesting data into Qdrant.

Run from project root:
    python scripts/ingest_data.py
"""
import sys
import os
from pathlib import Path

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from scripts.data_loader import DataLoader
from scripts.text_processor import TextProcessor
from app.services.qdrant_service import QdrantManager
from app.config.settings import get_settings
from loguru import logger


def main():
    """Main function to process and ingest data."""
    settings = get_settings()

    # Initialize components
    loader = DataLoader()
    processor = TextProcessor(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap
    )
    qdrant = QdrantManager()

    # Load raw data from data/ directory
    raw_data_path = Path(__file__).parent.parent / "data"
    logger.info(f"Loading data from {raw_data_path} directory...")

    documents = []
    # Load text files
    txt_docs = loader.load_directory(str(raw_data_path), '.txt')
    documents.extend(txt_docs)

    # Load JSON files
    json_docs = loader.load_directory(str(raw_data_path), '.json')
    documents.extend(json_docs)

    # Load Word documents
    docx_docs = loader.load_directory(str(raw_data_path), '.docx')
    documents.extend(docx_docs)

    logger.info(f"Loaded {len(documents)} documents")

    # Process documents
    logger.info("Processing documents...")
    all_chunks = []
    for doc in documents:
        chunks = processor.process_document(doc)
        all_chunks.extend(chunks)

    logger.info(f"Created {len(all_chunks)} chunks")

    # Index to Qdrant
    logger.info("Indexing to Qdrant...")
    qdrant.index_documents(all_chunks)

    logger.info("Data ingestion completed successfully!")


if __name__ == "__main__":
    main()
