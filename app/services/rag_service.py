"""RAG service for retrieval and generation."""
from typing import List, Dict, Any, Optional
from google import genai
from qdrant.client import QdrantManager
from config.settings import get_settings
from loguru import logger


class RAGService:
    """Service for RAG operations combining retrieval and generation."""
    
    def __init__(self):
        """Initialize RAG service."""
        self.settings = get_settings()
        self.qdrant = QdrantManager()
        
        # Initialize Gemini client
        if self.settings.gemini_api_key:
            self.gemini_client = genai.Client(api_key=self.settings.gemini_api_key)
        else:
            self.gemini_client = None
            logger.warning("Gemini API key not set. LLM generation will not work.")
    
    def retrieve_documents(
        self,
        query: str,
        top_k: Optional[int] = None,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Retrieve relevant documents from Qdrant.
        
        Args:
            query: User's query
            top_k: Number of documents to retrieve
            filters: Optional metadata filters
            
        Returns:
            List of retrieved documents
        """
        logger.info(f"Retrieving documents for query: {query}")
        results = self.qdrant.search(
            query=query,
            top_k=top_k,
            filter_conditions=filters
        )
        logger.info(f"Retrieved {len(results)} documents")
        return results
    
    def generate_answer(
        self,
        query: str,
        context_documents: List[Dict[str, Any]]
    ) -> str:
        """
        Generate answer using LLM based on retrieved context.
        
        Args:
            query: User's query
            context_documents: Retrieved context documents
            
        Returns:
            Generated answer
        """
        if not self.gemini_client:
            return "LLM not configured. Please set GEMINI_API_KEY."
        
        # Build context from documents
        context_texts = []
        for i, doc in enumerate(context_documents, 1):
            context_texts.append(f"[Document {i}]\n{doc['content']}")
        
        context = "\n\n".join(context_texts)
        
        # Build prompt
        system_instruction = """You are a helpful AI assistant. Answer the user's question based on the provided context documents. 
If the answer cannot be found in the context, say so clearly. Be concise and accurate."""
        
        user_prompt = f"""Context documents:
{context}

User question: {query}

Please provide a clear and accurate answer based on the context provided above."""
        
        # Generate response
        try:
            logger.info("Generating answer with Gemini")
            response = self.gemini_client.models.generate_content(
                model=self.settings.llm_model,
                contents=user_prompt,
                config={
                    'temperature': self.settings.temperature,
                    'max_output_tokens': self.settings.max_tokens,
                    'system_instruction': system_instruction
                }
            )
            
            answer = response.text
            logger.info("Answer generated successfully")
            return answer
            
        except Exception as e:
            logger.error(f"Error generating answer: {e}")
            return f"Error generating answer: {str(e)}"
    
    def chat(
        self,
        query: str,
        top_k: Optional[int] = None,
        filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Perform RAG: retrieve documents and generate answer.
        
        Args:
            query: User's query
            top_k: Number of documents to retrieve
            filters: Optional metadata filters
            
        Returns:
            Dict with answer and sources
        """
        # Retrieve relevant documents
        documents = self.retrieve_documents(query, top_k, filters)
        
        # Generate answer
        answer = self.generate_answer(query, documents)
        
        # Format response
        return {
            "answer": answer,
            "sources": documents,
            "query": query
        }
