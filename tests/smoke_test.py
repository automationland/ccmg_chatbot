"""Quick smoke-test for the CCMG evaluation runner."""
import asyncio, httpx, sys, re
sys.stdout.reconfigure(encoding="utf-8")

API = "http://localhost:8000"
SESSION = "0" * 24

def normalize(text):
    if not text: return ""
    return re.sub(r"\s+", " ", text.strip()).lower()

def extract_from_response(text):
    if not text: return ""
    t = normalize(text)
    # Pattern 1: "đáp án đúng: B" or "đáp án đúng: b. sai"
    m = re.search(r"đáp\s*án\s*(đúng\s*)?[:\s]+([a-e])", t)
    if m:
        return m.group(2).upper()
    # Other patterns
    for pattern in [
        r"đáp\s*án\s*(đúng\s*)?là[:\s]*([a-e])",
        r"correct\s*answer\s*(is\s*)?[:\s]*([a-e])",
        r"đúng\s+là[:\s]*([a-e])",
        r"→\s*([a-e])",
        r"=\s*([a-e])",
    ]:
        m = re.search(pattern, t)
        if m:
            return m.group(2 or 1).upper()
    segment = t[:300]
    for letter in ("e", "d", "c", "b", "a"):
        if re.search(rf"[*_>]\s*[a-e]\s*[<*_]", segment):
            return letter.upper()
        if re.search(rf"(?:^|[^a-z]){letter}(?:[.\):\s]|$)", segment):
            return letter.upper()
    return ""

async def main():
    async with httpx.AsyncClient(timeout=90.0) as client:
        print("=== Health check ===")
        h = await client.get(f"{API}/health")
        print(h.json())

        print("\n=== Test Q1 (GT=B) ===")
        q1 = "Theo quy định của Luật số: 27/2023/QH15 - Luật nhà ở, không được góp vốn bằng nhà ở thuộc sở hữu chung hợp nhất trong mọi trường hợp. A. Đúng B. Sai"
        r = await client.post(f"{API}/chat/", json={"query": q1, "session_id": SESSION, "top_k": 5})
        d = r.json()
        ans = d.get("answer", "")
        cb = extract_from_response(ans)
        print(f"GT=B | CB={cb} | Match={cb=='B'}")
        print(ans[:400])

        print("\n=== Test Q2 (GT=C) ===")
        q2 = "Theo Luật số: 27/2023/QH15 - Luật nhà ở, trường hợp cá nhân nước ngoài kết hôn với công dân Việt Nam sinh sống tại Việt Nam, thời hạn sở hữu nhà ở có bị giới hạn 50 năm không? A. Có, giới hạn 50 năm B. Có, giới hạn 70 năm C. Không, được hưởng quyền sở hữu như công dân Việt Nam. D. Phụ thuộc vào thời hạn giấy tờ"
        r = await client.post(f"{API}/chat/", json={"query": q2, "session_id": SESSION, "top_k": 5})
        d = r.json()
        ans = d.get("answer", "")
        cb = extract_from_response(ans)
        print(f"GT=C | CB={cb} | Match={cb=='C'}")
        print(ans[:400])

        print("\n=== Test Q3 (GT=E) ===")
        q3 = "Theo Luật số: 14/2022/QH15 - Luật Phòng, chống rửa tiền, trường hợp nào sau đây được coi là giao dịch đáng ngờ? A. Khách hàng từ chối cung cấp thông tin hoặc cung cấp thông tin nhận biết khách hàng không chính xác, không đầy đủ, không nhất quán. B. Khách hàng thuyết phục đối tượng báo cáo không báo cáo giao dịch cho cơ quan nhà nước có thẩm quyền. C. Khách hàng yêu cầu đối tượng báo cáo thực hiện giao dịch đúng trình tự, thủ tục theo quy định của pháp luật. D. Khách hàng cung cấp thông tin nhận biết khách hàng đầy đủ và nhất quán. E. Cả A và B đều đúng"
        r = await client.post(f"{API}/chat/", json={"query": q3, "session_id": SESSION, "top_k": 5})
        d = r.json()
        ans = d.get("answer", "")
        cb = extract_from_response(ans)
        print(f"GT=E | CB={cb} | Match={cb=='E'}")
        print(ans[:400])

        print("\n=== Test Q4 (GT=A) ===")
        q4 = "Theo Luật số: 29/2023/QH15 - Luật kinh doanh bất động sản, nhận định nào sau đây đúng? A. Tổ chức, cá nhân kinh doanh dịch vụ sàn giao dịch bất động sản phải thành lập doanh nghiệp kinh doanh dịch vụ bất động sản theo quy định của pháp luật B. Tổ chức, cá nhân kinh doanh dịch vụ sàn giao dịch bất động sản không phải thành lập doanh nghiệp C. Tổ chức, cá nhân kinh doanh dịch vụ sàn giao dịch bất động sản có thể thành lập doanh nghiệp hoặc không D. Tổ chức, cá nhân kinh doanh dịch vụ sàn giao dịch bất động sản có thể thành lập doanh nghiệp hoặc đăng ký hộ kinh doanh"
        r = await client.post(f"{API}/chat/", json={"query": q4, "session_id": SESSION, "top_k": 5})
        d = r.json()
        ans = d.get("answer", "")
        cb = extract_from_response(ans)
        print(f"GT=A | CB={cb} | Match={cb=='A'}")
        print(ans[:400])

        print("\n=== Done ===")

if __name__ == "__main__":
    asyncio.run(main())
