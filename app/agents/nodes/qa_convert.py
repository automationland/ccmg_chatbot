import json
import logging
import re

from langchain_core.language_models import BaseChatModel

from app.agents.state import CCMGState
from app.agents.helpers.llm_utils import _log_llm_usage
from app.schemas.qa import QAQueryV2

logger = logging.getLogger(__name__)

_QA_OPTION_SPLIT = re.compile(r'\b([A-ZĐ])([\)\.])\s+')

_QA_CONVERT_PROMPT = (
    "Bạn là chuyên gia xử lý dữ liệu trắc nghiệm cho kỳ thi CCMG.\n"
    "Nhiệm vụ: Trích xuất câu hỏi và các phương án trắc nghiệm từ input.\n\n"
    "Output phải là JSON với 2 key:\n"
    '  - "question": string — phần câu hỏi\n'
    '  - "options": object — mapping letter → text\n\n'
    "Quy tắc:\n"
    "1. Letter có thể là A, B, C, D, E... (không giới hạn số lượng).\n"
    "2. CHỈ xoá letter ở ĐẦU mỗi option, không xoá letter trong nội dung.\n"
    "3. KHÔNG bao gồm chữ cái trong nội dung text.\n"
    "4. CHỈ 2 key \"question\" và \"options\".\n"
    "5. JSON hợp lệ, parsed được bằng json.loads().\n\n"
    "Input:\n{query}\n\n"
    "Output (CHỈ JSON):\n"
)


def _qa_convert_regex(query: str) -> dict | None:
    """Try to split query into question + options using regex.

    Finds option markers (A., B., C., ...) and splits the query at
    the first match — everything before is the question text.
    """
    matches = list(_QA_OPTION_SPLIT.finditer(query))
    if len(matches) < 2:
        return None

    question_end = matches[0].start()
    question = query[:question_end].strip()
    if not question:
        return None

    options = {}
    for i, m in enumerate(matches):
        letter = m.group(1)
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(query)
        text = query[start:end].strip().rstrip("|").strip()
        options[letter] = text

    return {"question": question, "options": options}


def _build_qa_convert_query(llm: BaseChatModel):
    def qa_convert_query(state: CCMGState) -> dict:
        query = state["query"]

        result = _qa_convert_regex(query)
        if result:
            logger.info(f"[qa_convert:regex] question='{result['question'][:80]}' | options={len(result['options'])}")
            return {"qa_query_v2": QAQueryV2(question=result["question"], options=result["options"])}

        try:
            response = llm.invoke([{
                "role": "user",
                "content": _QA_CONVERT_PROMPT.format(query=query),
            }])
            _log_llm_usage(response, "qa_convert")
            raw = response.content if isinstance(response.content, str) else str(response.content)
            raw = raw.strip()
            if raw.startswith("```"):
                raw = re.sub(r'^```(?:json)?\s*', '', raw)
                raw = re.sub(r'\s*```$', '', raw)
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and "question" in parsed and "options" in parsed:
                logger.info(f"[qa_convert:llm] question='{parsed['question'][:80]}' | options={len(parsed['options'])}")
                return {"qa_query_v2": QAQueryV2(question=parsed["question"], options=parsed["options"])}
        except Exception as exc:
            logger.warning(f"[qa_convert:llm] failed ({exc}), returning None")

        logger.warning("[qa_convert] failed to parse any options, returning None")
        return {"qa_query_v2": None}

    return qa_convert_query
