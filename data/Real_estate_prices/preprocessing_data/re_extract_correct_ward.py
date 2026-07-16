import pandas as pd
import re
import pdfplumber
import os
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

pdf_path = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\Real-estate-prices-TPHCM.pdf"
csv_out = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\Real_estate_prices_fixed.csv"

data = []
current_phu_luc = ""
current_phuong_xa = ""

print("Bắt đầu trích xuất lại dữ liệu với tên Phường/Xã chuẩn...")

with pdfplumber.open(pdf_path) as pdf:
    for i in range(6, len(pdf.pages)):
        page = pdf.pages[i]
        text = page.extract_text()
        
        if not text:
            continue
            
        pl_match = re.search(r'(Phụ lục [IVX]+)', text)
        if pl_match:
            current_phu_luc = pl_match.group(1)
            
        px_match = re.search(r'BẢNG GIÁ ĐẤT (PHƯỜNG [\w\s]+|XÃ [\w\s]+|THỊ TRẤN [\w\s]+)', text)
        if px_match:
            current_phuong_xa = px_match.group(1).replace('\n', ' ').strip()
            
        tables = page.extract_tables()
        for table in tables:
            for row in table:
                cells = [str(x).strip().replace('\n', ' ') for x in row if x is not None]
                if not cells or len(cells) < 4:
                    continue
                
                if cells[0].isdigit():
                    stt = cells[0]
                    street = cells[1]
                    
                    if len(cells) == 6:
                        segment = cells[2]
                        res_price = cells[3]
                        com_price = cells[4]
                        prod_price = cells[5]
                    elif len(cells) >= 7:
                        segment = cells[2] + " - " + cells[3]
                        res_price = cells[4]
                        com_price = cells[5]
                        prod_price = cells[6]
                    else:
                        continue
                        
                    data.append({
                        "Phụ_lục": current_phu_luc,
                        "Tên_Phường_Xã": current_phuong_xa,
                        "STT": stt,
                        "Tên_đường": street,
                        "Đoạn_đường": segment,
                        "Giá_đất_ở": res_price,
                        "Giá_đất_TM_DV": com_price,
                        "Giá_đất_SXKD": prod_price,
                        "Trang": f"Page {i+1}"
                    })

df = pd.DataFrame(data)
df.to_csv(csv_out, index=False, encoding='utf-8-sig')
print(f"Đã trích xuất {len(df)} dòng dữ liệu chuẩn xác vào {csv_out}")
