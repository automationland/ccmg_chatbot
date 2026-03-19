import re
import streamlit as st
import requests
from typing import Dict, Any, Optional
import os
import json
import struct
import time
import threading
import io
import docx

# ==========================================
# Application Configuration
# ==========================================
API_URL = os.getenv("FASTAPI_BACKEND_URL", "http://localhost:8000")

st.set_page_config(
    page_title="CCMG - Trợ Lý Ôn Thi Môi Giới BĐS",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ==========================================
# ObjectId-style Session ID Generator
# ==========================================
_objectid_counter = 0
_objectid_lock = threading.Lock()

def generate_objectid() -> str:
    global _objectid_counter
    ts = int(time.time())
    rand = os.urandom(5)
    with _objectid_lock:
        _objectid_counter = (_objectid_counter + 1) % 0xFFFFFF
        counter = _objectid_counter
    oid = struct.pack(">I", ts) + rand + struct.pack(">I", counter)[1:]
    return oid.hex()

# ==========================================
# Markdown Line-break Fixer
# ==========================================
def format_md(text: str) -> str:
    """Đảm bảo mỗi \\n trong text từ LLM đều được render xuống dòng trong markdown."""
    text = re.sub(r'(?<! {2})\n', '  \n', text)
    return text

# ==========================================
# Session State Init
# ==========================================
if "session_id" not in st.session_state:
    st.session_state["session_id"] = generate_objectid()
if "chat_history" not in st.session_state:
    st.session_state["chat_history"] = []

# ==========================================
# Custom CSS
# ==========================================
st.markdown("""
<style>
    h1, h2, h3 { font-weight: 600; margin-bottom: 0.5rem; }

    .stButton>button {
        border-radius: 8px;
        font-weight: 500;
        transition: all 0.15s ease-in-out;
    }
    .stButton>button:hover { opacity: 0.88; }

    [data-testid="stMetricValue"] { color: #2563EB; font-weight: 700; }

    .stChatMessage {
        border-radius: 10px;
        padding: 1rem;
        margin-bottom: 0.75rem;
    }

    .welcome-box {
        text-align: center;
        padding: 3rem 2rem;
        color: #555;
    }
    .welcome-box h2 { color: #1e40af; font-size: 1.6rem; }
    .welcome-box p { font-size: 1.05rem; margin-top: 0.5rem; }

    .suggestion-chip {
        display: inline-block;
        background: #f0f4ff;
        border: 1px solid #c7d2fe;
        border-radius: 20px;
        padding: 0.45rem 1rem;
        margin: 0.3rem;
        font-size: 0.88rem;
        color: #3730a3;
        cursor: pointer;
        transition: background 0.15s;
    }
    .suggestion-chip:hover { background: #dbeafe; }
</style>
""", unsafe_allow_html=True)

# ==========================================
# Sidebar
# ==========================================
st.sidebar.title("⚖️ CCMG Legal Portal")
st.sidebar.markdown("---")
page = st.sidebar.radio(
    "Navigation",
    ["Chat Assistant", "Search Documents", "Data Management"],
    format_func=lambda x: {
        "Chat Assistant": "💬 Trợ lý ôn thi",
        "Search Documents": "🔎 Tra cứu văn bản",
        "Data Management": "📊 Quản lý dữ liệu",
    }[x],
)
st.sidebar.markdown("---")

if page == "Chat Assistant":
    st.sidebar.caption(f"Phiên: `{st.session_state['session_id']}`")

st.sidebar.markdown("---")
st.sidebar.caption("Hệ thống: Đang hoạt động 🟢")

# ==========================================
# Page: Chat Assistant (DEFAULT)
# ==========================================
if page == "Chat Assistant":
    st.header("💬 Trợ Lý Ôn Thi Chứng Chỉ Hành Nghề Môi Giới BĐS")

    if not st.session_state["chat_history"]:
        st.markdown("""
        <div class="welcome-box">
            <h2>Xin chào! 👋</h2>
            <p>Tôi là trợ lý AI giúp bạn ôn thi Chứng chỉ Hành nghề Môi giới Bất động sản.<br>
            Hãy đặt câu hỏi về Luật Đất đai, Luật Nhà ở, Luật Kinh doanh BĐS và các quy định liên quan.</p>
        </div>
        """, unsafe_allow_html=True)

        suggestions = [
            "Điều kiện cấp chứng chỉ hành nghề môi giới BĐS?",
            "Hành vi bị nghiêm cấm trong kinh doanh BĐS?",
            "Quyền và nghĩa vụ của người môi giới BĐS?",
            "Thu hồi đất được quy định như thế nào?",
        ]

        cols = st.columns(2)
        for i, suggestion in enumerate(suggestions):
            with cols[i % 2]:
                if st.button(f"💡 {suggestion}", key=f"sug_{i}", use_container_width=True):
                    st.session_state["_pending_question"] = suggestion
                    st.rerun()

    for msg in st.session_state["chat_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(format_md(msg["content"]))
            if msg.get("citations"):
                with st.expander("📚 Nguồn trích dẫn"):
                    for idx, cit in enumerate(msg["citations"], start=1):
                        meta = cit.get("metadata", {})
                        law_title = meta.get("law_title", "Nguồn")
                        exact_citation = meta.get("exact_citation", "")
                        label = f"{law_title} — {exact_citation}" if exact_citation else law_title
                        st.markdown(f"**[{idx}] {label}**")
                        st.caption(cit.get("content", "")[:300] + "...")

    pending = st.session_state.pop("_pending_question", None)
    prompt = st.chat_input("Nhập câu hỏi ôn thi của bạn...")
    question = pending or prompt

    if question:
        st.session_state["chat_history"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            placeholder = st.empty()
            placeholder.markdown("⏳ Đang tra cứu và phân tích...")

            try:
                payload = {
                    "query": question,
                    "session_id": st.session_state["session_id"],
                }
                response = requests.post(f"{API_URL}/chat/", json=payload, timeout=120)

                if response.status_code == 200:
                    data = response.json()
                    answer = data.get("answer", "Không có câu trả lời.")
                    citations = data.get("sources", [])

                    if "session_id" in data:
                        st.session_state["session_id"] = data["session_id"]

                    placeholder.markdown(format_md(answer))

                    if citations:
                        with st.expander("📚 Nguồn trích dẫn"):
                            for idx, cit in enumerate(citations, start=1):
                                meta = cit.get("metadata", {})
                                law_title = meta.get("law_title", "Nguồn")
                                exact_citation = meta.get("exact_citation", "")
                                label = f"{law_title} — {exact_citation}" if exact_citation else law_title
                                st.markdown(f"**[{idx}] {label}**")
                                st.caption(cit.get("content", "")[:300] + "...")

                    st.session_state["chat_history"].append({
                        "role": "assistant",
                        "content": answer,
                        "citations": citations,
                    })
                else:
                    err = f"Lỗi API [{response.status_code}]: {response.text}"
                    placeholder.markdown(f"**Lỗi:** {err}")
                    st.session_state["chat_history"].append({"role": "assistant", "content": f"Lỗi: {err}"})
            except requests.exceptions.RequestException as e:
                err = f"Không thể kết nối server: {e}"
                placeholder.markdown(f"**Lỗi:** {err}")
                st.session_state["chat_history"].append({"role": "assistant", "content": err})

# ==========================================
# Page: Search Documents
# ==========================================
elif page == "Search Documents":
    st.header(":material/search: Tra Cứu Văn Bản Pháp Luật")
    st.markdown("Tìm kiếm nội dung văn bản luật bằng semantic search.")

    SEARCH_LABELS = {
        "hybrid":     "🔀 Hybrid  (Dense + BM25 → RRF → ColBERT rerank)",
        "hybrid_rrf": "🟠 Hybrid RRF  (Dense + BM25 → RRF, no rerank)",
        "dense":      "🔵 Dense Only  (Semantic vector)",
        "sparse":     "🟡 Sparse Only  (BM25 keyword)",
        "colbert":    "🟢 ColBERT Only  (Late-interaction vector)",
    }
    SEARCH_DESCRIPTIONS = {
        "hybrid":     "Kết hợp semantic + keyword, hợp nhất RRF, rerank bằng ColBERT. Chính xác nhất.",
        "hybrid_rrf": "Kết hợp Dense + BM25, hợp nhất bằng RRF. Nhanh hơn hybrid vì bỏ qua bước rerank ColBERT.",
        "dense":      "Tìm kiếm thuần ngữ nghĩa dựa trên vector cosine similarity.",
        "sparse":     "Tìm kiếm từ khoá chính xác dựa trên BM25 sparse vector.",
        "colbert":    "Sử dụng trực tiếp vector ColBERT (late-interaction) để tính điểm MaxSim.",
    }

    search_type = st.selectbox(
        "Chiến lược tìm kiếm",
        options=list(SEARCH_LABELS.keys()),
        format_func=lambda x: SEARCH_LABELS[x],
    )
    st.caption(f"ℹ️ {SEARCH_DESCRIPTIONS[search_type]}")

    dense_candidates = sparse_candidates = rrf_candidates = None
    if search_type in ("hybrid", "hybrid_rrf"):
        with st.expander("⚙️ Advanced Pipeline Config", expanded=False):
            adv_col1, adv_col2, adv_col3 = st.columns(3)
            with adv_col1:
                dense_candidates = st.number_input(
                    "Dense candidates (Stage 1)",
                    min_value=1, max_value=200, value=20,
                    help="Số candidates lấy từ dense semantic search",
                )
            with adv_col2:
                sparse_candidates = st.number_input(
                    "Sparse candidates (Stage 1)",
                    min_value=1, max_value=200, value=20,
                    help="Số candidates lấy từ BM25 sparse search",
                )
            with adv_col3:
                rrf_candidates = st.number_input(
                    "RRF → ColBERT candidates (Stage 2)",
                    min_value=1, max_value=200, value=15,
                    help="Số candidates sau RRF đưa vào ColBERT reranker",
                )

    with st.form("search_form"):
        col1, col2 = st.columns([3, 1])
        with col1:
            query = st.text_input(
                "Nhập câu hỏi tra cứu...",
                placeholder="VD: Quy định về thu hồi đất...",
            )
        with col2:
            top_k = st.number_input("Top K", min_value=1, max_value=20, value=5)
        search_pressed = st.form_submit_button("Tìm kiếm 🔍", type="primary")

    if search_pressed and query:
        with st.spinner(f"Đang tìm kiếm — **{SEARCH_LABELS[search_type]}**..."):
            try:
                payload: dict = {
                    "query": query,
                    "top_k": int(top_k),
                    "search_type": search_type,
                }
                if search_type in ("hybrid", "hybrid_rrf"):
                    payload["dense_candidates"] = int(dense_candidates)
                    payload["sparse_candidates"] = int(sparse_candidates)
                    payload["rrf_candidates"] = int(rrf_candidates)

                started_at = time.perf_counter()
                response = requests.post(f"{API_URL}/search/", json=payload)
                elapsed_seconds = time.perf_counter() - started_at

                if response.status_code == 200:
                    data = response.json()
                    results = data.get("results", [])
                    execution_time = data.get("execution_time", elapsed_seconds)
                    st.success(
                        f"Tìm thấy **{len(results)}** kết quả trong **{execution_time:.2f}s** "
                        f"bằng {SEARCH_LABELS[search_type]}"
                    )

                    for idx, res in enumerate(results, start=1):
                        meta = res.get("metadata", {})
                        title = meta.get("law_title", "Unknown Title")
                        score = res.get("score", 0.0)
                        exact_citation = meta.get("exact_citation", "")
                        chapter = meta.get("chapter", "")
                        hierarchy_parts = [p for p in [chapter, exact_citation] if p]
                        hierarchy = " > ".join(hierarchy_parts)

                        with st.expander(f"[{idx}] {title}  —  Score: {score:.4f}"):
                            st.caption(
                                f"**Số hiệu:** {meta.get('law_no', 'N/A')}"
                                + (f" | {hierarchy}" if hierarchy else "")
                            )
                            st.markdown(res.get("content", ""))
                else:
                    st.error(f"Lỗi tìm kiếm [HTTP {response.status_code}]: {response.text}")
            except requests.exceptions.RequestException as e:
                st.error(f"Lỗi kết nối: {e}")
    elif search_pressed and not query:
        st.warning("Vui lòng nhập câu hỏi trước khi tìm kiếm.")

# ==========================================
# Page: Data Management
# ==========================================
elif page == "Data Management":
    st.header(":material/database: Quản Lý Dữ Liệu")
    st.markdown("Upload tài liệu mới vào hệ thống và giám sát vector database.")

    tab1, tab2 = st.tabs(["📤 Upload Tài Liệu", "📚 Xem Tài Liệu Đã Upload"])

    with tab1:
        st.subheader("Nạp tài liệu `.docx`")

        if "preview_data" not in st.session_state:
            st.session_state["preview_data"] = None

        layout_col1, layout_col2 = st.columns([1, 1], gap="large")

        with layout_col1:
            st.markdown("### Bước 1: Thông tin tài liệu")
            with st.form("upload_form"):
                law_id = st.text_input("Law ID (VD: luat-dat-dai-2024)")
                law_no = st.text_input("Số hiệu (VD: 31/2024/QH15)")
                law_title = st.text_input("Tên văn bản")
                signer = st.text_input("Người ký (VD: Vuong Dinh Hue)")

                col1, col2 = st.columns(2)
                with col1:
                    issued_date = st.date_input("Ngày ban hành").isoformat()
                    effective_date = st.date_input("Ngày hiệu lực").isoformat()
                with col2:
                    expiry_date = st.text_input("Ngày hết hạn (hoặc 'None')", value="None")
                    target_collection = st.text_input("Collection đích", value="")

                uploaded_file = st.file_uploader("Upload file (.docx, .doc)", type=['docx', 'doc'])
                preview_submitted = st.form_submit_button("Xem trước Chunks 🔍", type="primary")

                if preview_submitted:
                    if not law_id or not law_no or not law_title or not uploaded_file:
                        st.error("Vui lòng điền Law ID, Số hiệu, Tên văn bản và chọn file.")
                    else:
                        with st.spinner("Đang phân tích tài liệu..."):
                            try:
                                data = {
                                    "law_id": law_id,
                                    "law_no": law_no,
                                    "law_title": law_title,
                                    "issued_date": issued_date,
                                    "effective_date": effective_date,
                                    "signer": signer,
                                }
                                if expiry_date and expiry_date.lower() != "none":
                                    data["expiry_date"] = expiry_date

                                files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}

                                response = requests.post(f"{API_URL}/data/chunk-law", data=data, files=files, timeout=300)

                                if response.status_code == 200:
                                    st.session_state["preview_data"] = {
                                        "result": response.json(),
                                        "form_data": data,
                                        "file_name": uploaded_file.name,
                                        "file_bytes": uploaded_file.getvalue()
                                    }
                                    st.session_state["preview_limit"] = 10
                                    st.success("Phân tích hoàn tất! Xem kết quả bên phải.")
                                else:
                                    st.error(f"Lỗi [HTTP {response.status_code}]: {response.text}")
                            except requests.exceptions.RequestException as e:
                                st.error(f"Không thể kết nối backend: {e}")

        with layout_col2:
            st.markdown("### Bước 2: Kiểm tra dữ liệu")
            if st.session_state.get("preview_data"):
                pd = st.session_state["preview_data"]
                res = pd["result"]
                chunks = res.get("chunks", [])
                stats = res.get("stats", {})

                st.info(f"📄 **{pd['file_name']}** đã được tách thành **{len(chunks)} chunks** với **{stats.get('total_tokens', 0)} tokens**.")

                tab_preview_docs, tab_preview_json, tab_original = st.tabs(["📑 Nội dung Chunks", "{ } Raw JSON", "📄 Văn bản gốc"])

                with tab_preview_docs:
                    limit = st.session_state.get("preview_limit", 10)
                    with st.container(height=500, border=True):
                        for i, chunk in enumerate(chunks[:limit]):
                            meta = chunk.get("metadata", {})
                            with st.container(border=True):
                                st.caption(f"**Chunk ID:** {chunk.get('id')} | **Trích dẫn:** {meta.get('exact_citation')}")
                                st.write(chunk.get("content"))

                    if len(chunks) > limit:
                        if st.button(f"Xem thêm... ({limit}/{len(chunks)})", use_container_width=True):
                            st.session_state["preview_limit"] = limit + 10
                            st.rerun()

                with tab_preview_json:
                    st.json(chunks[:5])
                    if len(chunks) > 5:
                        st.caption(f"... còn {len(chunks) - 5} phần tử nữa.")

                with tab_original:
                    if pd["file_name"].endswith('.docx'):
                        try:
                            doc = docx.Document(io.BytesIO(pd["file_bytes"]))
                            original_text = "\n\n".join([p.text for p in doc.paragraphs if p.text.strip()])
                            st.text_area("Nội dung gốc", original_text, height=400, disabled=True)
                        except Exception as e:
                            st.error(f"Không thể hiển thị văn bản gốc: {e}")
                    else:
                        st.info("Chỉ hỗ trợ xem trước file .docx.")

                st.divider()
                st.markdown("### Xác nhận & Upload")
                if st.button("🚀 Upload lên Qdrant", type="primary", use_container_width=True):
                    with st.spinner("Đang upload và tạo embeddings..."):
                        try:
                            form_data = pd["form_data"]
                            if target_collection:
                                form_data["collection_name"] = target_collection

                            upload_files = {"file": (pd["file_name"], pd["file_bytes"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}

                            upload_res = requests.post(f"{API_URL}/data/ingest-law", data=form_data, files=upload_files, timeout=600)

                            if upload_res.status_code == 200:
                                result = upload_res.json()
                                st.success("✅ Tài liệu đã được nạp thành công!")

                                st.write("### 📈 Báo cáo nạp dữ liệu")
                                scol1, scol2, scol3 = st.columns(3)
                                scol1.metric("Chunks đã index", result.get("chunks_indexed", 0))
                                scol2.metric("Tổng Tokens", result.get("chunking_stats", {}).get("total_tokens", 0))
                                scol3.metric("Tổng Points", result.get("collection_total_points", 0))

                                st.session_state["preview_data"] = None
                            else:
                                st.error(f"Upload thất bại [HTTP {upload_res.status_code}]: {upload_res.text}")
                        except requests.exceptions.RequestException as e:
                            st.error(f"Không thể kết nối backend: {e}")
            else:
                st.info("👈 Điền thông tin và nhấn 'Xem trước Chunks' để xem kết quả.")

    with tab2:
        st.subheader("Thống kê Database")
        if st.button("Làm mới 🔄"):
            try:
                response = requests.get(f"{API_URL}/data/uploaded-laws")
                if response.status_code == 200:
                    data = response.json()
                    col1, col2 = st.columns(2)
                    col1.metric("Tổng tài liệu", data.get("total_laws", 0))
                    col2.metric("Tổng Chunks", data.get("total_chunks", 0))

                    st.write("### Tài liệu trong Qdrant")
                    if data.get("laws"):
                        for law in data["laws"]:
                            with st.expander(f"📄 {law.get('law_title', 'Unknown')} ({law.get('law_id', 'N/A')})"):
                                st.write(f"- **Số hiệu:** {law.get('law_no', 'N/A')}")
                                st.write(f"- **Số chunks:** {law.get('chunk_count', 0)}")
                    else:
                        st.info("Chưa có tài liệu nào. Hãy upload tài liệu mới.")
                else:
                    st.error(f"Lỗi [HTTP {response.status_code}]: {response.text}")
            except requests.exceptions.RequestException as e:
                st.error(f"Không thể kết nối backend: {e}")
