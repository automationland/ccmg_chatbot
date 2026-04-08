"""Reusable mock data and factory functions for Tavily web search tests."""

from typing import Dict, List, Any


# ────────────────────────────────────────────────────────────────────────────
# Mock Tavily API Responses
# ────────────────────────────────────────────────────────────────────────────

TAVILY_MCQ_RESPONSE = {
    "answer": "Theo Luật Nhà ở 2023, nhà ở là công trình xây dựng với mục đích để ở và phục vụ nhu cầu sinh hoạt của gia đình, cá nhân.",
    "results": [
        {
            "url": "https://example.com/law-housing-2023",
            "title": "Luật Nhà ở 2023",
            "content": "Điều 2 Khoản 1: Nhà ở là công trình xây dựng với mục đích để ở và phục vụ nhu cầu sinh hoạt của gia đình, cá nhân.",
        },
        {
            "url": "https://example.com/definition-housing",
            "title": "Định nghĩa Nhà Ở",
            "content": "Nhà ở phân biệt với các công trình khác bằng mục đích sinh hoạt và không có mục đích sản xuất công nghiệp.",
        },
        {
            "url": "https://example.com/housing-types",
            "title": "Các loại hình nhà ở",
            "content": "Luật quy định nhà ở gồm: nhà ở riêng lẻ, nhà chung cư, nhà lưu trú công nhân.",
        },
        {
            "url": "https://example.com/housing-requirements",
            "title": "Yêu cầu xây dựng nhà ở",
            "content": "Mọi công trình xây dựng nhà ở phải tuân thủ quyết định quy hoạch và tiêu chuẩn kỹ thuật quốc gia.",
        },
    ]
}

TAVILY_LOOKUP_RESPONSE = {
    "answer": "Điều 2 Luật Nhà ở 2023 định nghĩa về nhà ở: Nhà ở là công trình xây dựng với mục đích để ở và phục vụ nhu cầu sinh hoạt của gia đình, cá nhân.",
    "results": [
        {
            "url": "https://example.com/article-2",
            "title": "Điều 2 Luật Nhà ở - Định nghĩa",
            "content": "Điều 2. Giải thích từ ngữ\nKhoản 1. Nhà ở là công trình xây dựng với mục đích để ở và phục vụ nhu cầu sinh hoạt của gia đình, cá nhân.",
        },
        {
            "url": "https://example.com/article-2-clause-2",
            "title": "Điều 2 Khoản 2",
            "content": "Khoản 2. Công trình xây dựng gồm: nhà ở riêng lẻ, nhà chung cư, nhà lưu trú công nhân, nhà ở xã hội.",
        },
    ]
}

TAVILY_CONCEPT_RESPONSE = {
    "answer": "Bất động sản là quyền sở hữu, quyền sử dụng đất và công trình gắn liền với đất theo quy định của pháp luật.",
    "results": [
        {
            "url": "https://example.com/real-estate-def",
            "title": "Định nghĩa Bất động sản",
            "content": "Bất động sản bao gồm: đất, công trình xây dựng gắn trên đất, các quyền có liên quan đến đất.",
        },
        {
            "url": "https://example.com/types-of-real-estate",
            "title": "Phân loại bất động sản",
            "content": "Bất động sản gồm: đất nông nghiệp, đất phi nông nghiệp, nhà ở, công trình công cộng.",
        },
    ]
}

# ────────────────────────────────────────────────────────────────────────────
# Mock SerpAPI Responses
# ────────────────────────────────────────────────────────────────────────────

SERPAPI_MCQ_RESPONSE = {
    "text_blocks": [
        "Theo Luật Nhà ở 2023, nhà ở là công trình xây dựng với mục đích để ở và phục vụ nhu cầu sinh hoạt của gia đình, cá nhân. Đây là định nghĩa chính thức trong Điều 2 Khoản 1 của luật.",
        "Công trình được sử dụng cho cả mục đích ở và sản xuất công nghiệp không được coi là nhà ở theo định nghĩa của pháp luật.",
        "Mọi công trình xây dựng có mái che và tường bao nhưng không có mục đích sinh hoạt không được gọi là nhà ở.",
        "Các căn hộ trong dự án nhà ở thương mại là một loại hình nhà ở, nhưng không phải định nghĩa chung của nhà ở.",
    ],
    "markdown": "# Định nghĩa Nhà Ở Theo Luật 2023\n\nTheo Điều 2 Khoản 1 Luật Nhà ở 2023:\n\n**Nhà ở là công trình xây dựng với mục đích để ở và phục vụ nhu cầu sinh hoạt của gia đình, cá nhân.**\n\n## Các tiêu chí nhà ở\n\n- Công trình xây dựng\n- Mục đích chính: sinh hoạt\n- Phục vụ gia đình, cá nhân\n\n## Phân biệt với các loại công trình khác\n\n- KHÔNG phải: công trình với mục đích sản xuất\n- KHÔNG phải: công trình không có mục đích sinh hoạt\n- KHÔNG phải: chỉ dành cho thương mại cao cấp",
    "references": [
        {
            "index": 1,
            "title": "Luật Nhà ở 2023",
            "source": "website.gov.vn",
            "link": "https://example.com/housing-law-2023",
        },
        {
            "index": 2,
            "title": "Hướng dẫn áp dụng Luật Nhà ở",
            "source": "website.org.vn",
            "link": "https://example.com/housing-guidance",
        },
    ]
}

# ────────────────────────────────────────────────────────────────────────────
# Mock RAG Documents
# ────────────────────────────────────────────────────────────────────────────

def make_rag_doc(
    id: str = "doc1",
    law_id: str = "LNO2023",
    article_no: int = 2,
    clause_no: int = 1,
    content: str = "Nhà ở là công trình xây dựng với mục đích để ở...",
    score: float = 110.0,
) -> Dict[str, Any]:
    """Factory function to create RAG document mock."""
    return {
        "id": id,
        "content": content,
        "score": score,
        "metadata": {
            "law_id": law_id,
            "law_no": "27/2023/QH15",
            "law_title": "Luật Nhà ở 2023",
            "article_no": article_no,
            "clause_no": clause_no,
            "exact_citation": f"Điều {article_no} Khoản {clause_no}",
            "chunk_type": "clause",
            "source": "qdrant",
        }
    }


def make_rag_docs(num: int = 10, law_id: str = "LNO2023") -> List[Dict[str, Any]]:
    """Factory function to create multiple RAG documents."""
    docs = []
    articles = [2, 31, 95, 142, 157]  # Sample articles
    for i in range(num):
        article = articles[i % len(articles)]
        doc = make_rag_doc(
            id=f"chunk_{i+1}",
            law_id=law_id,
            article_no=article,
            clause_no=1,
            content=f"Điều {article}: Nội dung mẫu..." if i == 0 else f"Content chunk {i+1}",
            score=111.0 - (i * 0.3),
        )
        docs.append(doc)
    return docs


def make_tavily_response(
    answer: str = "AI-generated answer",
    num_results: int = 4,
    include_urls: bool = True,
) -> Dict[str, Any]:
    """Factory function to create Tavily API response."""
    results = []
    for i in range(num_results):
        result = {
            "title": f"Source {i+1}",
            "content": f"Content block {i+1} from web search result.",
        }
        if include_urls:
            result["url"] = f"https://example.com/source-{i+1}"
        results.append(result)

    return {
        "answer": answer,
        "results": results,
    }


def make_serpapi_response(
    num_blocks: int = 4,
    include_markdown: bool = True,
) -> Dict[str, Any]:
    """Factory function to create SerpAPI response."""
    text_blocks = [f"Text block {i+1} from SerpAPI results." for i in range(num_blocks)]

    references = [
        {
            "index": i + 1,
            "title": f"Reference {i+1}",
            "source": "website.com",
            "link": f"https://example.com/ref-{i+1}",
        }
        for i in range(min(3, num_blocks))
    ]

    response = {
        "text_blocks": text_blocks,
        "references": references,
    }

    if include_markdown:
        response["markdown"] = "# Results\n\nMarked down content from SerpAPI"

    return response


# ────────────────────────────────────────────────────────────────────────────
# State Mock Builders
# ────────────────────────────────────────────────────────────────────────────

def make_state(
    query: str = "Luật Nhà ở 2023 định nghĩa nhà ở như thế nào?",
    query_type: str = "concept",
    retrieved_docs: List[Dict[str, Any]] | None = None,
    web_provider: str = "tavily",
    web_text_blocks: List[str] | None = None,
) -> Dict[str, Any]:
    """Factory function to create a CCMGState mock."""
    if retrieved_docs is None:
        retrieved_docs = make_rag_docs(5)
    if web_text_blocks is None:
        web_text_blocks = ["Web block 1", "Web block 2"]

    return {
        "query": query,
        "query_type": query_type,
        "retrieved_docs": retrieved_docs,
        "web_provider": web_provider,
        "web_text_blocks": web_text_blocks,
        "web_markdown": "",
        "web_references": [],
        "messages": [],
        "search_params": {},
        "generation": "",
        "docs_relevant": True,
        "retrieval_retry": 0,
        "request_filters": None,
        "conversation_summary": "",
        "is_followup": False,
    }
