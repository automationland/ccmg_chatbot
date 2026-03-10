"""
AGENTS LAYER (app/agents)

The `agents` directory acts as the Orchestration and AI Reasoning layer for the project.
This is distinct from the `services` directory, which handles deterministic business logic
and external integrations (like Database, Vector Store, LLM pure generation).

Key Differences:
- `app/services`: Contains discrete, deterministic operations (SearchService, RAGService, QdrantManager).
                  These do NOT have conversational memory or independent tool-calling loops.
- `app/agents`: Contains LLM-driven autonomous agents (e.g., LegalAgent) using frameworks like
                LangChain or LangGraph. Agents have:
                1. System Prompts & Personas.
                2. Conversational Memory (Checkpointer).
                3. Tool Calling capabilities (found in `app/agents/tools`).

Workflow Pattern:
User Request -> FastAPI Router -> Agent (receives prompt & history) -> Agent decides to use Tool -> Tool calls Service -> Service returns data -> Agent formats final answer -> Router returns response.
"""

from app.agents.legal_agent import LegalAgent, get_legal_agent
from app.agents.llm_provider import build_llm

__all__ = ["LegalAgent", "get_legal_agent", "build_llm"]
