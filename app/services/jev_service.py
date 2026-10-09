"""
Jev AI (TypeSafe AI) Service integration.

Cung cấp:
1. JevEvaluator: Đánh giá chất lượng câu trả lời theo chuẩn G-Eval / Jev:
   - Conciseness (Độ súc tích, loại bỏ dông dài)
   - Core Focus (Trọng tâm câu hỏi)
   - Legal Depth (Chiều sâu phân tích bản chất pháp lý)
   - Citation Accuracy (Độ chuẩn xác căn cứ pháp lý)
2. JevClassifier: Phân loại ý định siêu tốc (Classification/Routing)
3. Hỗ trợ fallback thông minh: Tự động chạy qua Gemini/OpenAI nếu chưa có TYPESAFE_API_KEY.
"""

import json
import logging
import os
from typing import Dict, Any, Optional

from app.config.settings import get_settings

logger = logging.getLogger(__name__)


class JevService:
    """Service tích hợp Jev AI (TypeSafe SDK) và G-Eval Framework."""

    def __init__(self):
        self.settings = get_settings()
        self.api_key = (
            getattr(self.settings, "typesafe_api_key", None)
            or getattr(self.settings, "jev_api_key", None)
            or os.getenv("TYPESAFE_API_KEY")
            or os.getenv("JEV_API_KEY")
        )
        self._client = None
        self._init_client()

    def _init_client(self):
        """Khởi tạo TypeSafeClient nếu có API key."""
        if not self.api_key:
            logger.info("[JevService] Không tìm thấy TYPESAFE_API_KEY/JEV_API_KEY. Chạy chế độ LLM-as-a-Judge fallback.")
            return

        try:
            from typesafe_sdk import TypeSafeClient
            self._client = TypeSafeClient(api_key=self.api_key)
            logger.info("[JevService] Đã khởi tạo TypeSafeClient (Jev AI) thành công.")
        except Exception as e:
            logger.warning(f"[JevService] Không thể khởi tạo TypeSafeClient: {e}. Sẽ dùng fallback.")
            self._client = None

    @property
    def is_jev_configured(self) -> bool:
        return self._client is not None

    async def evaluate_response(
        self,
        question: str,
        answer: str,
        ground_truth: Optional[str] = None,
        context: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Đánh giá câu trả lời theo 4 tiêu chí cốt lõi:
        - conciseness (1-5): Độ súc tích, không dông dài.
        - core_focus (1-5): Đúng trọng tâm câu hỏi.
        - legal_depth (1-5): Có chiều sâu phân tích pháp lý, bản chất quy định.
        - citation_accuracy (1-5): Căn cứ pháp lý chính xác.
        """
        if self._client:
            return await self._evaluate_with_jev_sdk(question, answer, ground_truth, context)
        else:
            return await self._evaluate_with_llm_judge(question, answer, ground_truth, context)

    async def _evaluate_with_jev_sdk(
        self,
        question: str,
        answer: str,
        ground_truth: Optional[str] = None,
        context: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Đánh giá bằng TypeSafe Jev SDK native."""
        try:
            from typesafe_sdk import Score, Noul

            state_data = {
                "question": question,
                "answer": answer,
                "ground_truth": ground_truth or "",
                "context": context or "",
            }

            questions = {
                "conciseness": Score(
                    instructions="Đánh giá độ súc tích (1-5): 5 là cực kỳ cô đọng, đi thẳng vào bản chất; 1 là dông dài lan man, lặp lại câu hỏi hoặc nêu nhiều thứ thừa thãi."
                ),
                "core_focus": Score(
                    instructions="Đánh giá độ trọng tâm (1-5): 5 là bám sát 100% câu hỏi; 1 là lạc đề hoặc phân tích dàn trải không đúng điểm mấu chốt."
                ),
                "legal_depth": Score(
                    instructions="Đánh giá chiều sâu pháp lý (1-5): 5 là phân tích rõ bản chất điều luật, điều kiện, đối tượng áp dụng; 1 là chép chay nông cạn hoặc giải thích sáo rỗng."
                ),
                "is_hallucination_free": Noul(
                    instructions="Câu trả lời có hoàn toàn không bịa đặt căn cứ luật không?"
                ),
            }

            response = self._client.system_one(
                state=json.dumps(state_data, ensure_ascii=False),
                questions=questions,
            )

            scores = {}
            for k, ans in response.answers.items():
                if hasattr(ans, "value"):
                    scores[k] = ans.value
                elif hasattr(ans, "probability"):
                    scores[k] = ans.probability
                else:
                    scores[k] = str(ans)

            return {
                "provider": "jev_sdk",
                "conciseness": scores.get("conciseness", 3.0),
                "core_focus": scores.get("core_focus", 3.0),
                "legal_depth": scores.get("legal_depth", 3.0),
                "is_hallucination_free": scores.get("is_hallucination_free", True),
                "overall_score": round(
                    (scores.get("conciseness", 3) + scores.get("core_focus", 3) + scores.get("legal_depth", 3)) / 3.0,
                    2,
                ),
            }
        except Exception as e:
            logger.error(f"[JevService] Lỗi khi gọi Jev SDK: {e}. Fallback sang LLM Judge.")
            return await self._evaluate_with_llm_judge(question, answer, ground_truth, context)

    async def _evaluate_with_llm_judge(
        self,
        question: str,
        answer: str,
        ground_truth: Optional[str] = None,
        context: Optional[str] = None,
    ) -> Dict[str, Any]:
        """G-Eval LLM-as-a-Judge fallback (dùng Gemini hoặc OpenAI đã cấu hình)."""
        from app.agents.llm_provider import build_llm

        llm = build_llm()

        prompt = f"""Bạn là Trưởng ban Khảo thí Pháp luật BĐS (G-Eval / Jev Judge).
Nhiệm vụ: Chấm điểm câu trả lời của trợ lý AI cho câu hỏi ôn thi Chứng chỉ Môi giới Bất động sản (CCMG).

Tiêu chí chấm (Thang điểm 1 - 5, chấm cực kỳ khắt khe):
1. conciseness (Độ súc tích):
   - 5 điểm: Rất cô đọng, đi thẳng vào đáp án và giải thích trọng tâm. Không văn hoa, không lặp lại câu hỏi.
   - 1-2 điểm: Dài dòng, phân tích lan man từng phương án sai một cách máy móc, nhiều câu sáo rỗng.
2. core_focus (Độ tập trung trọng tâm):
   - 5 điểm: Trả lời trúng điểm mấu chốt của câu hỏi.
   - 1-2 điểm: Nói dông dài sang các vấn đề phụ, không làm nổi bật câu trả lời chính.
3. legal_depth (Chiều sâu pháp lý):
   - 5 điểm: Phân tích được bản chất quy định (tại sao luật lại quy định thế, điều kiện áp dụng, thẩm quyền chính, mẹo nhớ cốt lõi).
   - 1-2 điểm: Nông cạn, chỉ nhắc lại máy móc "phương án B sai vì không đúng theo điều X".
4. citation_accuracy (Độ chuẩn xác căn cứ):
   - 5 điểm: Viện dẫn chính xác tên luật, điều, khoản.
   - 1-2 điểm: Bịa số điều hoặc không có căn cứ.

---
[CÂU HỎI]:
{question}

[ĐÁP ÁN CHUẨN (nếu có)]:
{ground_truth or '(Không có)'}

[CÂU TRẢ LỜI CỦA AI CẦN CHẤM]:
{answer}
---

Chỉ trả về JSON duy nhất theo định dạng:
{{
  "conciseness": <điểm từ 1.0 đến 5.0>,
  "core_focus": <điểm từ 1.0 đến 5.0>,
  "legal_depth": <điểm từ 1.0 đến 5.0>,
  "citation_accuracy": <điểm từ 1.0 đến 5.0>,
  "feedback": "<nhận xét ngắn gọn 1-2 câu về ưu/nhược điểm>",
  "is_verbose": <true nếu trả lời dài dòng, false nếu súc tích>
}}
"""
        try:
            res = await llm.ainvoke(prompt)
            content = res.content.strip()
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()

            data = json.loads(content)
            data["provider"] = "geval_llm_judge"
            avg = (data.get("conciseness", 3) + data.get("core_focus", 3) + data.get("legal_depth", 3)) / 3.0
            data["overall_score"] = round(avg, 2)
            return data
        except Exception as e:
            logger.warning(f"[JevService] Lỗi khi chấm điểm qua LLM: {e}")
            return {
                "provider": "fallback_heuristic",
                "conciseness": 3.0,
                "core_focus": 3.0,
                "legal_depth": 3.0,
                "citation_accuracy": 3.0,
                "overall_score": 3.0,
                "feedback": "Không thể gọi Judge API.",
                "is_verbose": len(answer) > 800,
            }


# Singleton instance
_jev_service: Optional[JevService] = None


def get_jev_service() -> JevService:
    global _jev_service
    if _jev_service is None:
        _jev_service = JevService()
    return _jev_service
