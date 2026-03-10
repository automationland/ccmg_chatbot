import streamlit as st
import requests
import os
import json
import uuid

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
        with st.form("upload_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            
            with col1:
                law_id = st.text_input("Law ID (e.g., luat-dat-dai-2024)")
                law_no = st.text_input("Law Number (e.g., 31/2024/QH15)")
                law_title = st.text_input("Law Title")
                signer = st.text_input("Signer (e.g., Vuong Dinh Hue)")
                
            with col2:
                issued_date = st.date_input("Issued Date").isoformat()
                effective_date = st.date_input("Effective Date").isoformat()
                expiry_date = st.text_input("Expiry Date (Optional or 'None')", value="None")
                target_collection = st.text_input("Qdrant Collection (Leave empty for default)", value="")
                
            uploaded_file = st.file_uploader("Upload Law File (.docx, .doc)", type=['docx', 'doc'])
            submitted = st.form_submit_button("Start Ingestion Processing 🚀", type="primary")

            if submitted:
                if not law_id or not law_no or not law_title or not uploaded_file:
                    st.error("Please fill in Law ID, Law Number, Law Title, and select a file to upload.")
                else:
                    with st.spinner("Chunking and generating embeddings... This may take a few minutes depending on document size."):
                        try:
                            # Prepare form payload
                            data = {
                                "law_id": law_id,
                                "law_no": law_no,
                                "law_title": law_title,
                                "issued_date": issued_date,
                                "effective_date": effective_date,
                                "signer": signer,
                            }
                            if target_collection:
                                data["collection_name"] = target_collection
                            if expiry_date and expiry_date.lower() != "none":
                                data["expiry_date"] = expiry_date
                                
                            files = {"file": (uploaded_file.name, uploaded_file, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
                            
                            response = requests.post(f"{API_URL}/data/ingest-law", data=data, files=files, timeout=300)
                            
                            if response.status_code == 200:
                                result = response.json()
                                st.success(f"✅ Document successfully ingested into Qdrant!")
                                
                                # Show Quick Stats
                                st.write("### 📈 Ingestion Statistics")
                                scol1, scol2, scol3 = st.columns(3)
                                scol1.metric("Indexed Chunks", result.get("chunks_indexed", 0))
                                scol2.metric("Total Tokens", result.get("chunking_stats", {}).get("total_tokens", 0))
                                scol3.metric("Collection Total Points", result.get("collection_total_points", 0))
                                
                                with st.expander("View Full Report"):
                                    st.json(result)
                            else:
                                st.error(f"Ingestion failed [HTTP {response.status_code}]: {response.text}")
                        except requests.exceptions.RequestException as e:
                            st.error(f"Failed to connect to backend: {e}")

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
    
    with st.form("search_form"):
        col1, col2 = st.columns([3, 1])
        with col1:
            query = st.text_input("Enter your legal query...", placeholder="e.g., Quy định về thu hồi đất...")
        with col2:
            top_k = st.number_input("Top K Results", min_value=1, max_value=20, value=5)
            
        search_pressed = st.form_submit_button("Search 🔍", type="primary")
        
    if search_pressed and query:
        with st.spinner("Searching vector database..."):
            try:
                payload = {"query": query, "top_k": top_k}
                response = requests.post(f"{API_URL}/search/", json=payload)
                
                if response.status_code == 200:
                    data = response.json()
                    results = data.get("results", [])
                    st.success(f"Found {len(results)} pertinent chunks in {data.get('execution_time', 0):.2f}s!")
                    
                    for idx, res in enumerate(results, start=1):
                        meta = res.get("metadata", {})
                        title = meta.get("law_title", "Unknown Title")
                        score = res.get("score", 0.0)
                        
                        # Extract headings to make it look nicer
                        heading_1 = meta.get("heading_1", "")
                        heading_2 = meta.get("heading_2", "")
                        hierarchy = " > ".join([h for h in [heading_1, heading_2] if h])
                        
                        with st.expander(f"[{idx}] {title} (Score: {score:.3f})"):
                            st.caption(f"**Law No:** {meta.get('law_no', 'N/A')} | **Path:** {hierarchy}")
                            st.markdown(res.get("content", ""))
                else:
                    st.error(f"Search failed [HTTP {response.status_code}]: {response.text}")
            except requests.exceptions.RequestException as e:
                st.error(f"Connection error: {e}")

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
                    citations = data.get("citations", [])
                    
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
