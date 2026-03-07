from fastapi.testclient import TestClient

from app.agents.legal_agent import get_legal_agent
from app.core.exceptions import ChatProcessingError
from app.main import app


class FakeLegalAgent:
    def __init__(self, *, result=None, error=None):
        self.result = result
        self.error = error

    async def process_message(self, request):
        if self.error is not None:
            raise self.error
        return self.result


client = TestClient(app)


def test_chat_endpoint_returns_structured_sources():
    app.dependency_overrides[get_legal_agent] = lambda: FakeLegalAgent(
        result={
            "answer": "Tra loi",
            "sources": [
                {
                    "id": "chunk-1",
                    "content": "Noi dung",
                    "score": 0.88,
                    "metadata": {"law_id": "LAW-1"},
                }
            ],
            "query": "Hoi",
            "session_id": "507f1f77bcf86cd799439011",
        }
    )

    response = client.post("/chat/", json={"query": "Hoi"})

    app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()
    assert data["session_id"] == "507f1f77bcf86cd799439011"
    assert data["sources"][0]["id"] == "chunk-1"


def test_chat_endpoint_surfaces_safe_errors():
    app.dependency_overrides[get_legal_agent] = lambda: FakeLegalAgent(
        error=ChatProcessingError("backend exploded")
    )

    response = client.post("/chat/", json={"query": "Hoi"})

    app.dependency_overrides.clear()

    assert response.status_code == 502
    assert response.json()["detail"] == "Could not generate a chat response right now."
