import asyncio
import os
import sys
from pathlib import Path

# Force cache to Drive D
os.environ["HF_HOME"] = r"D:\hf_cache"
os.environ["HUGGINGFACE_HUB_CACHE"] = r"D:\hf_cache\hub"
os.environ["TORCH_HOME"] = r"D:\hf_cache\torch"
os.environ["FASTEMBED_CACHE_PATH"] = r"D:\hf_cache\fastembed"

# UTF-8 stdout
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.legal_agent import LegalAgent
from app.agents.llm_provider import build_llm
from app.schemas.chat import ChatRequest

async def main():
    agent = LegalAgent(llm=build_llm())
    q = (
        "Luật Kinh doanh bất động sản 2023 doanh nghiệp kinh doanh bất động sản phải đảm bảo "
        "tỷ lệ vốn chủ sở hữu bao nhiêu khi thực hiện dự án dưới 20 ha?\n"
        "A. Tối thiểu 10%.\n"
        "B. Tối thiểu 15%.\n"
        "C. Tối thiểu 20%.\n"
        "D. Tối thiểu 25%."
    )
    print("Sending query to LegalAgent...")
    resp = await agent.process_message(ChatRequest(query=q, session_id="test_depth_live", top_k=5))
    ans = resp.get("answer", "")
    print("\n" + "=" * 60)
    print("GENERATED ANSWER WITH NEW DEPTH PROMPT:")
    print("=" * 60)
    print(ans)
    print("=" * 60)

    out_file = Path(__file__).parent / "answer_output.txt"
    out_file.write_text(ans, encoding="utf-8")
    print(f"\nSaved to: {out_file}")

if __name__ == "__main__":
    asyncio.run(main())
