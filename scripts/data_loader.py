"""Data loader utilities for various file formats."""
from typing import List, Dict, Any
import json
import os
from pathlib import Path
from docx import Document


class DataLoader:
    """Load data from various file formats."""

    @staticmethod
    def load_txt(file_path: str) -> Dict[str, Any]:
        """
        Load text file.

        Args:
            file_path: Path to text file

        Returns:
            Document dict with content and metadata
        """
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()

        return {
            'content': content,
            'source': file_path,
            'filename': os.path.basename(file_path)
        }

    @staticmethod
    def load_docx(file_path: str) -> Dict[str, Any]:
        """
        Load Word .docx file.

        Args:
            file_path: Path to .docx file

        Returns:
            Document dict with content and metadata
        """
        doc = Document(file_path)
        content = "\n".join(
            para.text for para in doc.paragraphs if para.text.strip()
        )
        return {
            'content': content,
            'source': file_path,
            'filename': os.path.basename(file_path)
        }

    @staticmethod
    def load_json(file_path: str) -> List[Dict[str, Any]]:
        """
        Load JSON file containing documents.

        Args:
            file_path: Path to JSON file

        Returns:
            List of document dicts
        """
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # Handle both single doc and list of docs
        if isinstance(data, list):
            return data
        return [data]

    @staticmethod
    def load_directory(directory_path: str, file_extension: str = '.txt') -> List[Dict[str, Any]]:
        """
        Load all files of a specific type from a directory.

        Args:
            directory_path: Path to directory
            file_extension: File extension to filter (e.g., '.txt', '.json')

        Returns:
            List of document dicts
        """
        documents = []
        path = Path(directory_path)

        for file_path in path.rglob(f'*{file_extension}'):
            if file_extension == '.json':
                docs = DataLoader.load_json(str(file_path))
                documents.extend(docs)
            elif file_extension == '.txt':
                doc = DataLoader.load_txt(str(file_path))
                documents.append(doc)
            elif file_extension == '.docx':
                doc = DataLoader.load_docx(str(file_path))
                documents.append(doc)

        return documents
