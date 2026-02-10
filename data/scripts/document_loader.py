"""Document loader for Word and PDF files."""
from pathlib import Path
from typing import Dict, Any
import docx
from PyPDF2 import PdfReader


class DocumentLoader:
    """Load content from various document formats."""
    
    def load_document(self, file_path: str) -> str:
        """
        Load document and extract text content.
        
        Args:
            file_path: Path to document file
            
        Returns:
            Extracted text content
        """
        path = Path(file_path)
        extension = path.suffix.lower()
        
        if extension in ['.docx', '.doc']:
            return self._load_word(file_path)
        elif extension == '.pdf':
            return self._load_pdf(file_path)
        else:
            raise ValueError(f"Unsupported file format: {extension}")
    
    def _load_word(self, file_path: str) -> str:
        """
        Load Word document (.docx, .doc).
        
        Args:
            file_path: Path to Word file
            
        Returns:
            Extracted text
        """
        doc = docx.Document(file_path)
        
        # Extract text from paragraphs
        paragraphs = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                paragraphs.append(text)
        
        # Extract text from tables
        for table in doc.tables:
            for row in table.rows:
                row_text = []
                for cell in row.cells:
                    cell_text = cell.text.strip()
                    if cell_text:
                        row_text.append(cell_text)
                if row_text:
                    paragraphs.append(" | ".join(row_text))
        
        return "\n\n".join(paragraphs)
    
    def _load_pdf(self, file_path: str) -> str:
        """
        Load PDF document.
        
        Args:
            file_path: Path to PDF file
            
        Returns:
            Extracted text
        """
        reader = PdfReader(file_path)
        
        text_parts = []
        for page in reader.pages:
            text = page.extract_text()
            if text.strip():
                text_parts.append(text)
        
        return "\n\n".join(text_parts)
    
    def load_document_with_metadata(self, file_path: str) -> Dict[str, Any]:
        """
        Load document with metadata.
        
        Args:
            file_path: Path to document
            
        Returns:
            Dict with content and metadata
        """
        path = Path(file_path)
        content = self.load_document(file_path)
        
        return {
            'content': content,
            'filename': path.name,
            'extension': path.suffix,
            'size': path.stat().st_size,
            'source': str(path)
        }
