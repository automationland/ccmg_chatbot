"""AI Reviewer using Gemini to check chunk quality."""
from typing import List, Dict, Any
import json
from google import genai
from config.settings import get_settings
from loguru import logger


class AIReviewer:
    """Review chunks using Gemini AI."""
    
    def __init__(self):
        """Initialize AI reviewer."""
        self.settings = get_settings()
        self.client = genai.Client(api_key=self.settings.gemini_api_key)
        self.max_chunk_size = 5000  # Max chars per review batch
    
    def review_chunks(self, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Review chunks for quality and issues.
        
        Args:
            chunks: List of chunks to review
            
        Returns:
            Review result with status, summary, issues, recommendations
        """
        logger.info(f"Starting AI review for {len(chunks)} chunks")
        
        # Sample chunks for review (if too many)
        sample_chunks = self._sample_chunks(chunks)
        
        # Split into batches if needed
        batches = self._split_into_batches(sample_chunks)
        
        # Review each batch
        all_issues = []
        all_recommendations = []
        
        for i, batch in enumerate(batches):
            logger.info(f"Reviewing batch {i+1}/{len(batches)}")
            result = self._review_batch(batch)
            
            if result.get('issues'):
                all_issues.extend(result['issues'])
            if result.get('recommendations'):
                all_recommendations.extend(result['recommendations'])
        
        # Determine overall status
        status = 'good'
        if len(all_issues) > 5:
            status = 'error'
        elif len(all_issues) > 0:
            status = 'warning'
        
        # Create summary
        summary = self._create_summary(len(chunks), len(all_issues), status)
        
        return {
            'status': status,
            'summary': summary,
            'issues': all_issues[:10],  # Limit to top 10
            'recommendations': all_recommendations[:5],  # Limit to top 5
            'total_chunks_reviewed': len(sample_chunks),
            'total_chunks': len(chunks)
        }
    
    def _sample_chunks(self, chunks: List[Dict], max_sample: int = 50) -> List[Dict]:
        """Sample chunks if there are too many."""
        if len(chunks) <= max_sample:
            return chunks
        
        # Sample evenly distributed
        step = len(chunks) // max_sample
        return [chunks[i] for i in range(0, len(chunks), step)][:max_sample]
    
    def _split_into_batches(self, chunks: List[Dict]) -> List[List[Dict]]:
        """Split chunks into batches based on size."""
        batches = []
        current_batch = []
        current_size = 0
        
        for chunk in chunks:
            chunk_size = len(json.dumps(chunk, ensure_ascii=False))
            
            if current_size + chunk_size > self.max_chunk_size and current_batch:
                batches.append(current_batch)
                current_batch = []
                current_size = 0
            
            current_batch.append(chunk)
            current_size += chunk_size
        
        if current_batch:
            batches.append(current_batch)
        
        return batches
    
    def _review_batch(self, chunks: List[Dict]) -> Dict[str, Any]:
        """Review a batch of chunks."""
        # Prepare JSON for review
        json_data = json.dumps(chunks, ensure_ascii=False, indent=2)
        
        # Create prompt
        prompt = f"""Bạn là một chuyên gia về xử lý dữ liệu RAG (Retrieval-Augmented Generation).
Hãy phân tích các chunks JSON sau và tìm các vấn đề:

{json_data}

Hãy kiểm tra:
1. Độ dài chunks có phù hợp không (quá ngắn hoặc quá dài)
2. Nội dung có bị cắt ngang câu không
3. Có chunks trùng lặp không
4. Metadata có đầy đủ và chính xác không
5. Có chunks rỗng hoặc chỉ chứa ký tự đặc biệt không
6. Nội dung có mất thông tin quan trọng không

Trả lời theo format JSON:
{{
    "issues": ["vấn đề 1", "vấn đề 2", ...],
    "recommendations": ["đề xuất 1", "đề xuất 2", ...]
}}

Nếu không có vấn đề gì, trả về lists rỗng."""

        try:
            response = self.client.models.generate_content(
                model=self.settings.llm_model,
                contents=prompt,
                config={
                    'temperature': 0.3,
                    'max_output_tokens': 1000
                }
            )
            
            # Parse response
            response_text = response.text.strip()
            
            # Extract JSON from response
            if '```json' in response_text:
                json_str = response_text.split('```json')[1].split('```')[0].strip()
            elif '```' in response_text:
                json_str = response_text.split('```')[1].split('```')[0].strip()
            else:
                json_str = response_text
            
            result = json.loads(json_str)
            return result
            
        except Exception as e:
            logger.error(f"Error in AI review: {e}")
            return {
                'issues': [f"Lỗi AI review: {str(e)}"],
                'recommendations': []
            }
    
    def _create_summary(self, total: int, issues_count: int, status: str) -> str:
        """Create summary message."""
        if status == 'good':
            return f"Đã review {total} chunks. Không phát hiện vấn đề nghiêm trọng."
        elif status == 'warning':
            return f"Đã review {total} chunks. Phát hiện {issues_count} vấn đề cần lưu ý."
        else:
            return f"Đã review {total} chunks. Phát hiện {issues_count} vấn đề nghiêm trọng. Nên xem xét chunk lại."
