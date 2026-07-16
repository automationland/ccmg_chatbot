import pandas as pd
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

csv_path = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\extracted_all_pages.csv"
output_csv = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\Real_estate_prices_final.csv"

# Read the raw data
df = pd.read_csv(csv_path)

clean_data = []

for idx, row in df.iterrows():
    cells = [str(x).strip() for x in row.values[:-2] if pd.notna(x) and str(x).strip() != '']
    phu_luc = row['Phụ_lục']
    page = row['Trang']
    
    if not cells:
        continue
            
    if cells[0].isdigit():
        if len(cells) >= 6:
            stt = cells[0]
            street = cells[1]
            if len(cells) == 6:
                segment = cells[2]
                res_price = cells[3]
                com_price = cells[4]
                prod_price = cells[5]
            else:
                segment = cells[2] + " - " + cells[3]
                res_price = cells[4]
                com_price = cells[5]
                prod_price = cells[6] if len(cells) > 6 else ""
            
            clean_data.append({
                "Phụ_lục": phu_luc,
                "Tỉnh_Thành_Phố": "Thành phố Hồ Chí Minh", # Hardcoded based on PDF
                "STT": stt,
                "Tên_đường": street,
                "Đoạn_đường": segment,
                "Giá_đất_ở": res_price,
                "Giá_đất_TM_DV": com_price,
                "Giá_đất_SXKD": prod_price,
                "Trang": page
            })

clean_df = pd.DataFrame(clean_data)
# Lọc bỏ các dòng bị rác
clean_df = clean_df[clean_df['Tên_đường'] != '']
clean_df.to_csv(output_csv, index=False, encoding='utf-8-sig')
print(f"Hoàn thành! Đã lưu {len(clean_df)} dòng dữ liệu vào {output_csv}.")
