"""Streamlit UI cho RAG Data Processing Pipeline."""
import streamlit as st
import json
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent))

from data.scripts.document_loader import DocumentLoader
from data.scripts.chunking_algorithm import chunk_documents
from data.scripts.ai_reviewer import AIReviewer
from qdrant.client import QdrantManager
from config.settings import get_settings

# Page config
st.set_page_config(
    page_title="RAG Data Pipeline",
    page_icon="🤖",
    layout="wide"
)

# Initialize session state
if 'step' not in st.session_state:
    st.session_state.step = 1
if 'uploaded_files' not in st.session_state:
    st.session_state.uploaded_files = []
if 'extracted_text' not in st.session_state:
    st.session_state.extracted_text = []
if 'chunks' not in st.session_state:
    st.session_state.chunks = []
if 'ai_review_result' not in st.session_state:
    st.session_state.ai_review_result = None

settings = get_settings()

# Title
st.title("🤖 RAG Data Processing Pipeline")
st.markdown("---")

# Sidebar - Progress
with st.sidebar:
    st.header("📊 Quy trình")
    steps = [
        "1️⃣ Upload Documents",
        "2️⃣ Chunking",
        "3️⃣ AI Review",
        "4️⃣ Upload to Qdrant"
    ]
    for i, step in enumerate(steps, 1):
        if i < st.session_state.step:
            st.success(step)
        elif i == st.session_state.step:
            st.info(step)
        else:
            st.text(step)
    
    st.markdown("---")
    st.caption(f"Collection: {settings.qdrant_collection_name}")
    st.caption(f"Model: {settings.llm_model}")

# ==================== STEP 1: Upload Documents ====================
if st.session_state.step == 1:
    st.header("1️⃣ Upload Documents")
    st.write("Chọn các file Word/PDF để xử lý")
    
    uploaded_files = st.file_uploader(
        "Chọn file(s)",
        type=['docx', 'doc', 'pdf'],
        accept_multiple_files=True,
        help="Hỗ trợ file .docx, .doc, .pdf"
    )
    
    if uploaded_files:
        st.success(f"✅ Đã chọn {len(uploaded_files)} file(s)")
        
        # Display uploaded files
        st.subheader("📄 Danh sách file:")
        for file in uploaded_files:
            col1, col2 = st.columns([3, 1])
            with col1:
                st.text(f"📎 {file.name}")
            with col2:
                st.caption(f"{file.size / 1024:.1f} KB")
        
        st.markdown("---")
        
        col1, col2 = st.columns([1, 4])
        with col1:
            if st.button("🚀 Tiến hành xử lý", type="primary", use_container_width=True):
                with st.spinner("Đang đọc nội dung file..."):
                    loader = DocumentLoader()
                    extracted = []
                    
                    for file in uploaded_files:
                        try:
                            # Save temp file
                            temp_path = Path("data/raw") / file.name
                            temp_path.parent.mkdir(parents=True, exist_ok=True)
                            
                            with open(temp_path, "wb") as f:
                                f.write(file.getbuffer())
                            
                            # Extract text
                            text = loader.load_document(str(temp_path))
                            extracted.append({
                                'filename': file.name,
                                'content': text,
                                'size': file.size
                            })
                            
                        except Exception as e:
                            st.error(f"❌ Lỗi đọc {file.name}: {str(e)}")
                    
                    st.session_state.uploaded_files = uploaded_files
                    st.session_state.extracted_text = extracted
                    st.session_state.step = 2
                    st.rerun()

# ==================== STEP 2: Chunking ====================
elif st.session_state.step == 2:
    st.header("2️⃣ Chunking Documents")
    
    # Display extracted text summary
    st.subheader("📝 Tổng quan nội dung:")
    for doc in st.session_state.extracted_text:
        with st.expander(f"📄 {doc['filename']} ({len(doc['content'])} ký tự)"):
            st.text_area(
                "Preview:",
                doc['content'][:500] + "..." if len(doc['content']) > 500 else doc['content'],
                height=150,
                disabled=True
            )
    
    st.markdown("---")
    
    # Chunking parameters
    col1, col2, col3 = st.columns(3)
    with col1:
        chunk_size = st.number_input(
            "Chunk Size",
            min_value=100,
            max_value=2000,
            value=settings.chunk_size,
            step=50
        )
    with col2:
        chunk_overlap = st.number_input(
            "Chunk Overlap",
            min_value=0,
            max_value=500,
            value=settings.chunk_overlap,
            step=10
        )
    with col3:
        st.metric("Số tài liệu", len(st.session_state.extracted_text))
    
    col1, col2, col3 = st.columns([1, 1, 3])
    with col1:
        if st.button("⬅️ Quay lại", use_container_width=True):
            st.session_state.step = 1
            st.rerun()
    
    with col2:
        if st.button("✂️ Bắt đầu Chunking", type="primary", use_container_width=True):
            with st.spinner("Đang chunking documents..."):
                try:
                    # Process chunking
                    chunks = chunk_documents(
                        st.session_state.extracted_text,
                        chunk_size=chunk_size,
                        chunk_overlap=chunk_overlap
                    )
                    
                    st.session_state.chunks = chunks
                    st.success(f"✅ Đã tạo {len(chunks)} chunks!")
                    st.session_state.step = 3
                    st.rerun()
                    
                except Exception as e:
                    st.error(f"❌ Lỗi chunking: {str(e)}")

# ==================== STEP 3: Preview & AI Review ====================
elif st.session_state.step == 3:
    st.header("3️⃣ Preview & AI Review")
    
    # Display chunks
    st.subheader(f"📦 Đã tạo {len(st.session_state.chunks)} chunks")
    
    # Preview JSON
    with st.expander("🔍 Preview JSON Data", expanded=True):
        json_preview = json.dumps(
            st.session_state.chunks[:5],  # Show first 5 chunks
            ensure_ascii=False,
            indent=2
        )
        st.code(json_preview, language="json")
        
        if len(st.session_state.chunks) > 5:
            st.caption(f"Hiển thị 5/{len(st.session_state.chunks)} chunks đầu tiên...")
    
    # Download JSON
    json_full = json.dumps(st.session_state.chunks, ensure_ascii=False, indent=2)
    st.download_button(
        label="💾 Tải xuống JSON đầy đủ",
        data=json_full,
        file_name="chunks.json",
        mime="application/json"
    )
    
    st.markdown("---")
    
    # AI Review section
    st.subheader("🤖 AI Review với Gemini")
    st.write("Để AI kiểm tra chất lượng chunks và phát hiện vấn đề")
    
    col1, col2, col3 = st.columns([1, 1, 3])
    with col1:
        if st.button("⬅️ Quay lại", use_container_width=True):
            st.session_state.step = 2
            st.rerun()
    
    with col2:
        if st.button("🔍 AI Review", type="primary", use_container_width=True):
            with st.spinner("AI đang phân tích..."):
                try:
                    reviewer = AIReviewer()
                    result = reviewer.review_chunks(st.session_state.chunks)
                    st.session_state.ai_review_result = result
                    st.rerun()
                    
                except Exception as e:
                    st.error(f"❌ Lỗi AI review: {str(e)}")
    
    # Display AI review result
    if st.session_state.ai_review_result:
        st.markdown("---")
        st.subheader("📋 Kết quả AI Review:")
        
        result = st.session_state.ai_review_result
        
        # Overall status
        if result['status'] == 'good':
            st.success("✅ " + result['summary'])
        elif result['status'] == 'warning':
            st.warning("⚠️ " + result['summary'])
        else:
            st.error("❌ " + result['summary'])
        
        # Detailed feedback
        if result.get('issues'):
            with st.expander("⚠️ Vấn đề phát hiện"):
                for issue in result['issues']:
                    st.warning(f"• {issue}")
        
        if result.get('recommendations'):
            with st.expander("💡 Đề xuất"):
                for rec in result['recommendations']:
                    st.info(f"• {rec}")
        
        # Action buttons
        st.markdown("---")
        col1, col2, col3 = st.columns([1, 1, 3])
        
        with col1:
            if st.button("🔄 Chunk lại", use_container_width=True):
                st.session_state.step = 2
                st.session_state.ai_review_result = None
                st.rerun()
        
        with col2:
            if result['status'] in ['good', 'warning']:
                if st.button("✅ Tiếp tục", type="primary", use_container_width=True):
                    st.session_state.step = 4
                    st.rerun()

# ==================== STEP 4: Upload to Qdrant ====================
elif st.session_state.step == 4:
    st.header("4️⃣ Upload to Qdrant")
    
    st.subheader("📊 Tóm tắt:")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Số chunks", len(st.session_state.chunks))
    with col2:
        st.metric("Collection", settings.qdrant_collection_name)
    with col3:
        st.metric("Embedding Model", settings.embedding_model.split('/')[-1])
    
    st.markdown("---")
    
    # Upload confirmation
    st.warning("⚠️ Bạn sắp đẩy dữ liệu lên Qdrant. Hành động này không thể hoàn tác!")
    
    col1, col2, col3 = st.columns([1, 1, 3])
    with col1:
        if st.button("⬅️ Quay lại", use_container_width=True):
            st.session_state.step = 3
            st.rerun()
    
    with col2:
        if st.button("🚀 Upload to Qdrant", type="primary", use_container_width=True):
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            try:
                # Initialize Qdrant
                status_text.text("Đang kết nối Qdrant...")
                qdrant = QdrantManager()
                progress_bar.progress(20)
                
                # Upload chunks
                status_text.text("Đang tạo embeddings và upload...")
                qdrant.index_documents(st.session_state.chunks)
                progress_bar.progress(80)
                
                # Get collection info
                status_text.text("Đang xác nhận...")
                info = qdrant.get_collection_info()
                progress_bar.progress(100)
                
                st.success("🎉 Upload thành công!")
                st.balloons()
                
                # Display results
                st.markdown("---")
                st.subheader("✅ Kết quả:")
                col1, col2 = st.columns(2)
                with col1:
                    st.metric("Tổng documents trong collection", info['points_count'])
                with col2:
                    st.metric("Chunks vừa thêm", len(st.session_state.chunks))
                
                # Reset button
                if st.button("🔄 Xử lý batch mới", use_container_width=True):
                    st.session_state.step = 1
                    st.session_state.uploaded_files = []
                    st.session_state.extracted_text = []
                    st.session_state.chunks = []
                    st.session_state.ai_review_result = None
                    st.rerun()
                
            except Exception as e:
                st.error(f"❌ Lỗi upload: {str(e)}")
                progress_bar.empty()
                status_text.empty()

# Footer
st.markdown("---")
st.caption("🤖 RAG Data Pipeline | Powered by Streamlit + Qdrant + Gemini")
