"""Qdrant client for vector database operations."""
from typing import List, Dict, Any, Optional
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue
)
from sentence_transformers import SentenceTransformer
from config.settings import get_settings
from loguru import logger
import uuid


class QdrantManager:
    """Manager for Qdrant vector database operations."""
    
    def __init__(self):
        """Initialize Qdrant client and embedding model."""
        self.settings = get_settings()
        
        # Initialize Qdrant client
        # Load all configuration from environment variables via settings
        if self.settings.qdrant_api_key:
            self.client = QdrantClient(
                host=self.settings.qdrant_host,
                port=self.settings.qdrant_port,
                api_key=self.settings.qdrant_api_key
            )
        else:
            self.client = QdrantClient(
                host=self.settings.qdrant_host,
                port=self.settings.qdrant_port
            )
        
        # Initialize embedding model
        self.embedding_model = SentenceTransformer(self.settings.embedding_model)
        self.vector_size = self.embedding_model.get_sentence_embedding_dimension()
        
        # Collection name
        self.collection_name = self.settings.qdrant_collection_name
        
        # Ensure collection exists
        self._ensure_collection()
    
    def _ensure_collection(self):
        """Create collection if it doesn't exist."""
        collections = self.client.get_collections().collections
        collection_names = [col.name for col in collections]
        
        if self.collection_name not in collection_names:
            logger.info(f"Creating collection: {self.collection_name}")
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=self.vector_size,
                    distance=Distance.COSINE
                )
            )
            logger.info(f"Collection {self.collection_name} created successfully")
    
    def embed_text(self, text: str) -> List[float]:
        """
        Generate embedding for text.
        
        Args:
            text: Text to embed
            
        Returns:
            Embedding vector
        """
        return self.embedding_model.encode(text).tolist()
    
    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts.
        
        Args:
            texts: List of texts to embed
            
        Returns:
            List of embedding vectors
        """
        embeddings = self.embedding_model.encode(texts)
        return [emb.tolist() for emb in embeddings]
    
    def index_documents(self, documents: List[Dict[str, Any]], batch_size: int = 100):
        """
        Index documents into Qdrant.
        
        Args:
            documents: List of document dicts with 'content' field
            batch_size: Number of documents to index at once
        """
        total = len(documents)
        logger.info(f"Indexing {total} documents...")
        
        for i in range(0, total, batch_size):
            batch = documents[i:i + batch_size]
            
            # Extract texts and generate embeddings
            texts = [doc['content'] for doc in batch]
            embeddings = self.embed_batch(texts)
            
            # Create points
            points = []
            for doc, embedding in zip(batch, embeddings):
                point_id = str(uuid.uuid4())
                payload = {k: v for k, v in doc.items()}
                
                points.append(
                    PointStruct(
                        id=point_id,
                        vector=embedding,
                        payload=payload
                    )
                )
            
            # Upload to Qdrant
            self.client.upsert(
                collection_name=self.collection_name,
                points=points
            )
            
            logger.info(f"Indexed {min(i + batch_size, total)}/{total} documents")
    
    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
        filter_conditions: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Search for similar documents.
        
        Args:
            query: Search query text
            top_k: Number of results to return
            filter_conditions: Optional metadata filters
            
        Returns:
            List of search results with content and metadata
        """
        if top_k is None:
            top_k = self.settings.top_k
        
        # Generate query embedding
        query_vector = self.embed_text(query)
        
        # Build filter if provided
        search_filter = None
        if filter_conditions:
            conditions = [
                FieldCondition(
                    key=key,
                    match=MatchValue(value=value)
                )
                for key, value in filter_conditions.items()
            ]
            search_filter = Filter(must=conditions)
        
        # Search
        results = self.client.search(
            collection_name=self.collection_name,
            query_vector=query_vector,
            limit=top_k,
            query_filter=search_filter
        )
        
        # Format results
        formatted_results = []
        for result in results:
            formatted_results.append({
                'id': result.id,
                'score': result.score,
                'content': result.payload.get('content', ''),
                'metadata': {k: v for k, v in result.payload.items() if k != 'content'}
            })
        
        return formatted_results
    
    def delete_collection(self):
        """Delete the collection."""
        self.client.delete_collection(collection_name=self.collection_name)
        logger.info(f"Collection {self.collection_name} deleted")
    
    def get_collection_info(self) -> Dict[str, Any]:
        """Get collection statistics."""
        info = self.client.get_collection(collection_name=self.collection_name)
        return {
            'name': self.collection_name,
            'vectors_count': info.vectors_count,
            'points_count': info.points_count,
            'status': info.status
        }
