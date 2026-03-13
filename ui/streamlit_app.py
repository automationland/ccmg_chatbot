import streamlit as st
import requests
from typing import Dict, Any, Optional
import os
import json
import uuid
import io
import docx
import time

# ==========================================
# Application Configuration
# ==========================================
API_URL = os.getenv("FASTAPI_BACKEND_URL", "http://localhost:8000")

st.set_page_config(
    page_title="CCMG Legal Portal",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Initialize session state variables
if "session_id" not in st.session_state:
    st.session_state["session_id"] = str(uuid.uuid4())
if "chat_history" not in st.session_state:
    st.session_state["chat_history"] = []

# ==========================================
# UI/UX Pro Max Custom CSS
# ==========================================
st.markdown("""
<style>
    /* Styling headers */
    h1, h2, h3 {
        font-weight: 600;
        margin-bottom: 0.5rem;
    }
    
    /* Clean buttons */
    .stButton>button {
        border-radius: 6px;
        font-weight: 500;
        transition: all 0.2s ease-in-out;
    }
    .stButton>button:hover {
        opacity: 0.9;
    }
    
    /* Metrics box */
    [data-testid="stMetricValue"] {
        color: #2563EB;
        font-weight: 700;
    }
    
    /* Chat message styling */
    .stChatMessage {
        border-radius: 8px;
        padding: 1rem;
        margin-bottom: 1rem;
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# Sidebar Navigation
# ==========================================
st.sidebar.title(":material/balance: CCMG Legal Portal")
st.sidebar.markdown("---")
page = st.sidebar.radio(
    "Navigation",
    ["Data Management", "Search Documents", "Chat Assistant"],
    format_func=lambda x: {
        "Data Management": "📊 Data Management", 
        "Search Documents": "🔎 Search Documents", 
        "Chat Assistant": "💬 Chat Assistant"
    }[x]
)
st.sidebar.markdown("---")
st.sidebar.caption("System Status: Online 🟢")
st.sidebar.caption(f"Session ID: `{st.session_state['session_id'][:8]}...`")

# ==========================================
# Page: Data Management
# ==========================================
if page == "Data Management":
    st.header(":material/database: Data Management Repository")
    st.markdown("Upload new laws into the system and monitor the vector database.")
    
    tab1, tab2 = st.tabs(["📤 Upload New Law Document", "📚 View Uploaded Laws"])
    
    # ---------------- Upload Law ----------------
    with tab1:
        st.subheader("Ingest `.docx` Document")
        
        # State management for two-step process
        if "preview_data" not in st.session_state:
            st.session_state["preview_data"] = None
            
        layout_col1, layout_col2 = st.columns([1, 1], gap="large")
        
        with layout_col1:
            st.markdown("### Step 1: Document Details")
            with st.form("upload_form"):
                law_id = st.text_input("Law ID (e.g., luat-dat-dai-2024)")
                law_no = st.text_input("Law Number (e.g., 31/2024/QH15)")
                law_title = st.text_input("Law Title")
                signer = st.text_input("Signer (e.g., Vuong Dinh Hue)")
                
                col1, col2 = st.columns(2)
                with col1:
                    issued_date = st.date_input("Issued Date").isoformat()
                    effective_date = st.date_input("Effective Date").isoformat()
                with col2:
                    expiry_date = st.text_input("Expiry Date (Optional or 'None')", value="None")
                    target_collection = st.text_input("Target Collection", value="")
                    
                uploaded_file = st.file_uploader("Upload Law File (.docx, .doc)", type=['docx', 'doc'])
                preview_submitted = st.form_submit_button("Preview Chunks 🔍", type="primary")

                if preview_submitted:
                    if not law_id or not law_no or not law_title or not uploaded_file:
                        st.error("Please fill in Law ID, Law Number, Law Title, and select a file to upload.")
                    else:
                        with st.spinner("Analyzing document and generating chunks for preview..."):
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
                                    st.success("Analysis complete! Review the chunks on the right.")
                                else:
                                    st.error(f"Preview failed [HTTP {response.status_code}]: {response.text}")
                            except requests.exceptions.RequestException as e:
                                st.error(f"Failed to connect to backend: {e}")

        with layout_col2:
            st.markdown("### Step 2: Data Validation")
            if st.session_state.get("preview_data"):
                pd = st.session_state["preview_data"]
                res = pd["result"]
                chunks = res.get("chunks", [])
                stats = res.get("stats", {})
                
                st.info(f"📄 **{pd['file_name']}** has been parsed into **{len(chunks)} chunks** with **{stats.get('total_tokens', 0)} tokens**.")
                
                tab_preview_docs, tab_preview_json, tab_original = st.tabs(["📑 Rendered Content Preview", "{ } Raw JSON Chunks", "📄 Original Text"])
                
                with tab_preview_docs:
                    st.markdown("*(Previewing the parsed chunks as they will be inserted)*")
                    limit = st.session_state.get("preview_limit", 10)
                    
                    with st.container(height=500, border=True):
                        for i, chunk in enumerate(chunks[:limit]):
                            meta = chunk.get("metadata", {})
                            with st.container(border=True):
                                st.caption(f"**Chunk ID:** {chunk.get('id')} | **Citation:** {meta.get('exact_citation')}")
                                st.write(chunk.get("content"))
                                
                    if len(chunks) > limit:
                        if st.button(f"Load more... ({limit}/{len(chunks)})", use_container_width=True):
                            st.session_state["preview_limit"] = limit + 10
                            st.rerun()
                        
                with tab_preview_json:
                    st.json(chunks[:5])
                    if len(chunks) > 5:
                        st.caption(f"... plus {len(chunks) - 5} more elements.")
                        
                with tab_original:
                    if pd["file_name"].endswith('.docx'):
                        try:
                            doc = docx.Document(io.BytesIO(pd["file_bytes"]))
                            original_text = "\n\n".join([p.text for p in doc.paragraphs if p.text.strip()])
                            st.text_area("Original Document Content", original_text, height=400, disabled=True)
                        except Exception as e:
                            st.error(f"Could not render original document: {e}")
                    else:
                        st.info("Original text preview is only available for .docx files.")
                
                st.divider()
                st.markdown("### Confirm and Upload")
                if st.button("🚀 Confirm & Upload to Qdrant", type="primary", use_container_width=True):
                    with st.spinner("Uploading chunks to Qdrant and generating embeddings..."):
                        try:
                            form_data = pd["form_data"]
                            if target_collection:
                                form_data["collection_name"] = target_collection
                                
                            upload_files = {"file": (pd["file_name"], pd["file_bytes"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
                            
                            upload_res = requests.post(f"{API_URL}/data/ingest-law", data=form_data, files=upload_files, timeout=600)
                            
                            if upload_res.status_code == 200:
                                result = upload_res.json()
                                st.success(f"✅ Document successfully ingested into Qdrant!")
                                
                                st.write("### 📈 Final Ingestion Report")
                                scol1, scol2, scol3 = st.columns(3)
                                scol1.metric("Indexed Chunks", result.get("chunks_indexed", 0))
                                scol2.metric("Total Tokens", result.get("chunking_stats", {}).get("total_tokens", 0))
                                scol3.metric("Collection Total Points", result.get("collection_total_points", 0))
                                
                                # Reset preview data after successful upload
                                st.session_state["preview_data"] = None
                            else:
                                st.error(f"Upload failed [HTTP {upload_res.status_code}]: {upload_res.text}")
                        except requests.exceptions.RequestException as e:
                                st.error(f"Failed to connect to backend: {e}")
            else:
                st.info("👈 Please fill in the details and click 'Preview Chunks' to see the result here.")

    # ---------------- View Laws ----------------
    with tab2:
        st.subheader("Database Statistics")
        if st.button("Refresh Data 🔄"):
            try:
                response = requests.get(f"{API_URL}/data/uploaded-laws")
                if response.status_code == 200:
                    data = response.json()
                    col1, col2 = st.columns(2)
                    col1.metric("Total Documents", data.get("total_laws", 0))
                    col2.metric("Total Embedded Chunks", data.get("total_chunks", 0))
                    
                    st.write("### Documents in Qdrant")
                    if data.get("laws"):
                        for law in data["laws"]:
                            with st.expander(f"📄 {law.get('law_title', 'Unknown')} ({law.get('law_id', 'N/A')})"):
                                st.write(f"- **Law No:** {law.get('law_no', 'N/A')}")
                                st.write(f"- **Total Chunks Exists:** {law.get('chunk_count', 0)}")
                    else:
                        st.info("No documents found in the database. Please upload some.")
                else:
                    st.error(f"Failed to fetch stats [HTTP {response.status_code}]: {response.text}")
            except requests.exceptions.RequestException as e:
                 st.error(f"Failed to connect to backend: {e}")

# ==========================================
# Page: Search Documents
# ==========================================
elif page == "Search Documents":
    st.header(":material/search: Document Vector Search")
    st.markdown("Search for specific legal articles using semantic similarity.")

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

    # ── Search type selector — OUTSIDE form để reactive ──────────────────────
    search_type = st.selectbox(
        "Search Strategy",
        options=list(SEARCH_LABELS.keys()),
        format_func=lambda x: SEARCH_LABELS[x],
    )
    st.caption(f"ℹ️ {SEARCH_DESCRIPTIONS[search_type]}")

    # ── Advanced pipeline config — chỉ hiện khi chọn hybrid ─────────────────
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

    # ── Form chỉ chứa query + top_k + submit ─────────────────────────────────
    with st.form("search_form"):
        col1, col2 = st.columns([3, 1])
        with col1:
            query = st.text_input(
                "Enter your legal query...",
                placeholder="e.g., Quy định về thu hồi đất...",
            )
        with col2:
            top_k = st.number_input("Top K Results", min_value=1, max_value=20, value=5)
        search_pressed = st.form_submit_button("Search 🔍", type="primary")

    if search_pressed and query:
        with st.spinner(f"Searching — **{SEARCH_LABELS[search_type]}**..."):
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
                        f"Found **{len(results)}** results in **{execution_time:.2f}s** "
                        f"using {SEARCH_LABELS[search_type]}"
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
                                f"**Law No:** {meta.get('law_no', 'N/A')}"
                                + (f" | {hierarchy}" if hierarchy else "")
                            )
                            st.markdown(res.get("content", ""))
                else:
                    st.error(f"Search failed [HTTP {response.status_code}]: {response.text}")
            except requests.exceptions.RequestException as e:
                st.error(f"Connection error: {e}")
    elif search_pressed and not query:
        st.warning("Please enter a query before searching.")

# ==========================================
# Page: Chat Assistant
# ==========================================
elif page == "Chat Assistant":
    st.header(":material/chat: Legal RAG Assistant")
    st.markdown("Discuss legal issues, ask questions, and get precise citations from the verified vector database.")
    
    # Render chat history
    for msg in st.session_state["chat_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if "citations" in msg and msg["citations"]:
                with st.expander("📚 Citations & Sources"):
                    for idx, cit in enumerate(msg["citations"], start=1):
                        st.markdown(f"**[{idx}] {cit.get('metadata', {}).get('law_title', 'Source')}**")
                        st.caption(cit.get("content", "")[:300] + "...")

    # Chat input
    if prompt := st.chat_input("Ask a legal question..."):
        # Append user message
        st.session_state["chat_history"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
            
        # Call Assistant
        with st.chat_message("assistant"):
            message_placeholder = st.empty()
            message_placeholder.markdown("*(Thinking...)*")
            
            try:
                payload = {
                    "query": prompt,
                    "session_id": st.session_state["session_id"]
                }
                response = requests.post(f"{API_URL}/chat/", json=payload)
                
                if response.status_code == 200:
                    data = response.json()
                    answer = data.get("answer", "No answer provided.")
                    # Sửa lại từ 'citations' thành 'sources' vì schema backend (ChatResponse) trả về key 'sources'
                    citations = data.get("sources", [])
                    
                    # LƯU Ý QUAN TRỌNG: Cập nhật lại session_id từ backend
                    if "session_id" in data:
                        st.session_state["session_id"] = data["session_id"]
                    
                    # Display Answer
                    message_placeholder.markdown(answer)
                    
                    # Display Citations if existed
                    if citations:
                        with st.expander("📚 Citations & Sources"):
                            for idx, cit in enumerate(citations, start=1):
                                st.markdown(f"**[{idx}] {cit.get('metadata', {}).get('law_title', 'Source')}**")
                                st.caption(cit.get("content", "")[:300] + "...")
                                
                    # Save to history
                    st.session_state["chat_history"].append({
                        "role": "assistant",
                        "content": answer,
                        "citations": citations
                    })
                else:
                    # Request failed
                    err_msg = f"API Error [{response.status_code}]: {response.text}"
                    message_placeholder.markdown(f"**Error:** {err_msg}")
                    st.session_state["chat_history"].append({"role": "assistant", "content": f"Error: {err_msg}"})
                    
            except requests.exceptions.RequestException as e:
                err_msg = f"Connection failed: {e}"
                message_placeholder.markdown(f"**Error:** {err_msg}")
                st.session_state["chat_history"].append({"role": "assistant", "content": err_msg})
