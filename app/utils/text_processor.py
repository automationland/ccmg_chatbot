"""Text processing utilities for RAG data preparation."""
from typing import List, Dict, Any
import re


class TextProcessor:
    """General-purpose text cleaner and chunker for generic documents."""

    def __init__(self, chunk_size: int = 512, chunk_overlap: int = 50):
        """
        Args:
            chunk_size: Maximum character length of each chunk.
            chunk_overlap: Character overlap between consecutive chunks.
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def clean_text(self, text: str) -> str:
        """Normalize whitespace and strip unsupported characters."""
        text = re.sub(r'\s+', ' ', text)
        text = re.sub(r'[^\w\s.,!?;:()\-\']', '', text)
        return text.strip()

    def chunk_text(self, text: str) -> List[str]:
        """Split text into overlapping fixed-size chunks, breaking at sentences."""
        chunks: List[str] = []
        start = 0
        length = len(text)

        while start < length:
            end = start + self.chunk_size
            if end < length:
                sentence_end = max(
                    text.rfind('.', start, end),
                    text.rfind('!', start, end),
                    text.rfind('?', start, end),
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
        Convert a raw document dict into a list of chunk dicts with metadata.

        Args:
            document: Must contain 'content' key; other keys are preserved as metadata.

        Returns:
            List of chunk dicts: {'content', 'chunk_index', 'total_chunks', ...metadata}
        """
        content = document.get('content', '')
        cleaned = self.clean_text(content)
        chunks = self.chunk_text(cleaned)

        meta = {k: v for k, v in document.items() if k != 'content'}
        total = len(chunks)

        return [
            {'content': chunk, 'chunk_index': i, 'total_chunks': total, **meta}
            for i, chunk in enumerate(chunks)
        ]
