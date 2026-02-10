"""
Chunking algorithm for document processing.

TODO: Implement your custom chunking algorithm here.
This file is intentionally left for you to implement based on your requirements.

Expected function signature:
    chunk_documents(documents, chunk_size, chunk_overlap) -> List[Dict]

Example implementation structure:
"""

from typing import List, Dict, Any
import re


def chunk_documents(
    documents: List[Dict[str, Any]], 
    chunk_size: int = 512,
    chunk_overlap: int = 50
) -> List[Dict[str, Any]]:
    """
    Chunk documents into smaller pieces.
    
    Args:
        documents: List of document dicts with 'content' and 'filename'
        chunk_size: Maximum characters per chunk
        chunk_overlap: Characters to overlap between chunks
        
    Returns:
        List of chunk dicts, each representing a point for Qdrant
        
    Example output format:
    [
        {
            "content": "chunk text content...",
            "metadata": {
                "source": "document.docx",
                "chunk_index": 0,
                "total_chunks": 10,
                "chunk_size": 512
            }
        },
        ...
    ]
    """
    
    # ============================================================
    # TODO: IMPLEMENT YOUR CHUNKING ALGORITHM HERE
    # ============================================================
    
    # Example basic implementation (you should customize this):
    chunks = []
    
    for doc in documents:
        content = doc.get('content', '')
        filename = doc.get('filename', 'unknown')
        
        # Simple chunking by size
        doc_chunks = _simple_chunk(content, chunk_size, chunk_overlap)
        
        # Add metadata to each chunk
        for i, chunk_text in enumerate(doc_chunks):
            chunk = {
                "content": chunk_text,
                "metadata": {
                    "source": filename,
                    "chunk_index": i,
                    "total_chunks": len(doc_chunks),
                    "chunk_size": len(chunk_text)
                }
            }
            chunks.append(chunk)
    
    return chunks


def _simple_chunk(text: str, chunk_size: int, overlap: int) -> List[str]:
    """
    Simple chunking implementation (basic example).
    
    TODO: Replace this with your preferred algorithm:
    - Semantic chunking
    - Sentence-based chunking  
    - Paragraph-based chunking
    - Custom business logic chunking
    """
    chunks = []
    start = 0
    text_length = len(text)
    
    while start < text_length:
        end = start + chunk_size
        
        # Try to break at sentence boundary
        if end < text_length:
            # Look for sentence ending
            sentence_end = max(
                text.rfind('.', start, end),
                text.rfind('!', start, end),
                text.rfind('?', start, end),
                text.rfind('\n', start, end)
            )
            if sentence_end > start:
                end = sentence_end + 1
        
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        
        start = end - overlap if end < text_length else text_length
    
    return chunks


# ============================================================
# CUSTOMIZE BELOW FOR YOUR SPECIFIC NEEDS
# ============================================================

def advanced_chunking_example(
    text: str,
    strategy: str = 'semantic'
) -> List[str]:
    """
    Example of more advanced chunking strategies.
    
    Args:
        text: Text to chunk
        strategy: 'semantic', 'paragraph', 'sentence', etc.
        
    Returns:
        List of chunks
    """
    
    if strategy == 'paragraph':
        # Split by paragraphs
        chunks = [p.strip() for p in text.split('\n\n') if p.strip()]
        return chunks
    
    elif strategy == 'sentence':
        # Split by sentences (simple regex)
        sentences = re.split(r'[.!?]+', text)
        chunks = [s.strip() for s in sentences if s.strip()]
        return chunks
    
    elif strategy == 'semantic':
        # TODO: Implement semantic chunking
        # - Use sentence embeddings
        # - Group semantically similar sentences
        # - Create coherent chunks
        raise NotImplementedError("Semantic chunking not implemented yet")
    
    else:
        raise ValueError(f"Unknown strategy: {strategy}")


# Add your custom functions below:
# def your_custom_chunking_function():
#     pass
