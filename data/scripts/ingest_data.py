"""Main script for processing and ingesting data into Qdrant."""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from data.scripts.data_loader import DataLoader
from data.scripts.text_processor import TextProcessor
from qdrant.client import QdrantManager
from config.settings import get_settings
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
    
    # Load raw data
    logger.info("Loading data from data/raw directory...")
    raw_data_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'raw')
    
    documents = []
    # Load text files
    txt_docs = loader.load_directory(raw_data_path, '.txt')
    documents.extend(txt_docs)
    
    # Load JSON files
    json_docs = loader.load_directory(raw_data_path, '.json')
    documents.extend(json_docs)
    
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
