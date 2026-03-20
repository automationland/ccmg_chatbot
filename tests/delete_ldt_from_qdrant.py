import sys
import os

# Add root project dir to path to import app modules
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.services.qdrant_service import QdrantManager
from qdrant_client.models import Filter, FieldCondition, MatchValue
from app.core.logger import logger

def main():
    try:
        manager = QdrantManager()
        collection_name = manager.collection_name
        
        logger.info(f"Connecting to Qdrant collection: {collection_name}")
        
        # Define the filter to target law_id="LDT"
        filter_condition = Filter(
            must=[
                FieldCondition(
                    key="law_id",
                    match=MatchValue(value="LDT")
                )
            ]
        )
        
        # Check if the points exist
        records, next_offset = manager.client.scroll(
            collection_name=collection_name,
            scroll_filter=filter_condition,
            limit=1,
            with_payload=False,
            with_vectors=False
        )
        
        if not records:
             logger.info(f"No points found with law_id='LDT' in collection {collection_name}.")
             return

        logger.info("Found points with law_id='LDT'. Proceeding to delete...")
        
        # Delete points matching the filter
        operation_info = manager.client.delete(
            collection_name=collection_name,
            points_selector=filter_condition
        )
        
        logger.info(f"Points deleted successfully. Operation info: {operation_info}")
        
    except Exception as e:
        logger.error(f"Error during deletion: {e}")

if __name__ == "__main__":
    main()
