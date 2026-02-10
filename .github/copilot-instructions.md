# RAG Chatbot Project - Copilot Instructions

## Project Overview
This is a RAG (Retrieval-Augmented Generation) chatbot project using FastAPI and Qdrant vector database.

## Tech Stack
- **Backend Framework**: FastAPI
- **Vector Database**: Qdrant
- **Language**: Python 3.9+
- **LLM Integration**: OpenAI/Anthropic APIs

## Project Structure
- `app/`: Main application code
  - `api/`: FastAPI routes and endpoints
  - `services/`: Business logic and RAG implementation
  - `models/`: Data models and schemas
- `data/`: Data processing and ingestion
  - `raw/`: Raw data files
  - `processed/`: Cleaned and processed data
  - `scripts/`: Data processing scripts
- `qdrant/`: Vector database integration
- `config/`: Configuration files
- `utils/`: Utility functions

## Development Guidelines
- Follow PEP 8 style guide
- Use type hints for all functions
- Write docstrings for classes and functions
- Keep functions focused and small
- Use async/await for I/O operations
