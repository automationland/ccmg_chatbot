"""Data processing utilities for text cleaning and chunking."""
from typing import List, Dict, Any
import re


class TextProcessor:
    """Text processing utilities for RAG data preparation."""
    
    def __init__(self, chunk_size: int = 512, chunk_overlap: int = 50):
        """
        Initialize text processor.
        
        Args:
            chunk_size: Maximum size of each text chunk
            chunk_overlap: Number of characters to overlap between chunks
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
    
    def clean_text(self, text: str) -> str:
        """
        Clean and normalize text.
        
        Args:
            text: Raw text to clean
            
        Returns:
            Cleaned text
        """
        # Remove extra whitespace
        text = re.sub(r'\s+', ' ', text)
        
        # Remove special characters but keep punctuation
        text = re.sub(r'[^\w\s.,!?;:()\-\']', '', text)
        
        # Trim
        text = text.strip()
        
        return text
    
    def chunk_text(self, text: str) -> List[str]:
        """
        Split text into overlapping chunks.
        
        Args:
            text: Text to chunk
            
        Returns:
            List of text chunks
        """
        chunks = []
        start = 0
        text_length = len(text)
        
        while start < text_length:
            end = start + self.chunk_size
            
            # Try to break at sentence boundary
            if end < text_length:
                # Look for sentence ending punctuation
                sentence_end = max(
                    text.rfind('.', start, end),
                    text.rfind('!', start, end),
                    text.rfind('?', start, end)
                )
                if sentence_end > start:
                    end = sentence_end + 1
            
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            
            start = end - self.chunk_overlap
        
        return chunks
    
    def process_document(self, document: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Process a document into chunks with metadata.
        
        Args:
            document: Document dict with 'content' and optional metadata
            
        Returns:
            List of processed chunks with metadata
        """
        content = document.get('content', '')
        cleaned_text = self.clean_text(content)
        chunks = self.chunk_text(cleaned_text)
        
        processed_chunks = []
        for i, chunk in enumerate(chunks):
            chunk_data = {
                'content': chunk,
                'chunk_index': i,
                'total_chunks': len(chunks),
                **{k: v for k, v in document.items() if k != 'content'}
            }
            processed_chunks.append(chunk_data)
        
        return processed_chunks
