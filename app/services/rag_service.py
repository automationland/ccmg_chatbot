"""RAG service — retrieval-only search and full RAG chat."""
from typing import List, Dict, Any, Optional
from google import genai
from app.schemas.chat import ChatResponse, DocumentChunk
from app.schemas.data import SearchResponse
from app.config.settings import get_settings
from app.core.logger import logger
from app.services.search_service import SearchService


class RAGService:
    """Service for RAG operations combining retrieval and generation."""

    def __init__(self):
        self.settings = get_settings()
        self.search_service = SearchService()

        if self.settings.gemini_api_key:
            self.gemini_client = genai.Client(api_key=self.settings.gemini_api_key)
        else:
            self.gemini_client = None
            logger.warning("Gemini API key not set. LLM generation will not work.")

    def retrieve_documents(
        self,
        query: str,
        top_k: Optional[int] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve relevant documents from Qdrant.

        Args:
            query: User's query.
            top_k: Number of documents to retrieve.
            filters: Optional metadata filters.

        Returns:
            List of raw document dicts.
        """
        logger.info(f"Retrieving documents for query: {query}")
        typed_results = self.search_service.search(query=query, top_k=top_k, filters=filters)
        results = [
            {
                "id": chunk.id,
                "content": chunk.content,
                "score": chunk.score,
                "metadata": chunk.metadata,
            }
            for chunk in typed_results.results
        ]
        logger.info(f"Retrieved {len(results)} documents")
        return results

    def generate_answer(
        self,
        query: str,
        context_documents: List[Dict[str, Any]],
    ) -> str:
        """
        Generate answer using LLM based on retrieved context.

        Args:
            query: User's query.
            context_documents: Retrieved context documents.

        Returns:
            Generated answer string.
        """
        if not self.gemini_client:
            return "LLM not configured. Please set GEMINI_API_KEY."

        context = "\n\n".join(
            f"[Document {i}]\n{doc['content']}"
            for i, doc in enumerate(context_documents, 1)
        )
        system_instruction = (
            "You are a helpful AI assistant. Answer the user's question based on the "
            "provided context documents. If the answer cannot be found in the context, "
            "say so clearly. Be concise and accurate."
        )
        user_prompt = (
            f"Context documents:\n{context}\n\n"
            f"User question: {query}\n\n"
            "Please provide a clear and accurate answer based on the context provided above."
        )

        try:
            logger.info("Generating answer with Gemini")
            response = self.gemini_client.models.generate_content(
                model=self.settings.llm_model,
                contents=user_prompt,
                config={
                    "temperature": self.settings.temperature,
                    "max_output_tokens": self.settings.max_tokens,
                    "system_instruction": system_instruction,
                },
            )
            logger.info("Answer generated successfully")
            return response.text
        except Exception as e:
            logger.error(f"Error generating answer: {e}")
            return f"Error generating answer: {str(e)}"

    def chat(
        self,
        query: str,
        top_k: Optional[int] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> ChatResponse:
        """
        Full RAG pipeline: retrieve documents → generate answer.

        Args:
            query: User's query.
            top_k: Number of documents to retrieve.
            filters: Optional metadata filters.

        Returns:
            Typed ChatResponse with answer and source DocumentChunks.
        """
        raw_docs = self.retrieve_documents(query, top_k, filters)
        answer = self.generate_answer(query, raw_docs)
        sources = [
            DocumentChunk(
                id=str(doc["id"]),
                content=doc["content"],
                score=doc["score"],
                metadata=doc["metadata"],
            )
            for doc in raw_docs
        ]
        return ChatResponse(answer=answer, sources=sources, query=query)

    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> SearchResponse:
        """
        Retrieval-only: search documents without LLM generation.

        Args:
            query: User's search query.
            top_k: Max results to return.
            filters: Optional metadata filters.

        Returns:
            Typed SearchResponse with DocumentChunk list.
        """
        raw_docs = self.retrieve_documents(query, top_k, filters)
        chunks = [
            DocumentChunk(
                id=str(doc["id"]),
                content=doc["content"],
                score=doc["score"],
                metadata=doc["metadata"],
            )
            for doc in raw_docs
        ]
        return SearchResponse(query=query, results=chunks)
