import pandas as pd
import re

csv_path = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\extracted_all_pages.csv"
output_csv = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\Mapping_Table_KhuVuc.csv"

df = pd.read_csv(csv_path)

mapping_data = []
current_khu_vuc = ""

for idx, row in df.iterrows():
    col0 = str(row['Col_0']).strip()
    col1 = str(row['Col_1']).strip()
    col2 = str(row['Col_2']).strip()
    
    # Update current khu_vuc if col0 is valid
    if col0 != 'nan' and col0 != '':
        if "KHU VỰC" in col0.upper() and not col0.upper() == "KHU VỰC":
            current_khu_vuc = col0
            
    # Skip header rows
    if "KHU VỰC" in col0.upper() and col0.upper() == "KHU VỰC":
        continue
    if "TÊN" in col1.upper() or "STT" in col2.upper():
        continue
        
    ten_xa = col1 if col1 != 'nan' else ''
    stt = col2 if col2 != 'nan' else ''
    
    if ten_xa == '' and col0 != 'nan' and ('Phường' in col0 or 'Xã' in col0 or 'Thị trấn' in col0):
        ten_xa = col0
        
    if stt and stt.isdigit():
        mapping_data.append({
            "Tên_xã_mới": ten_xa,
            "STT_Gốc": stt,
            "Khu_Vực": current_khu_vuc
        })

mapping_df = pd.DataFrame(mapping_data)
# Save as CSV with correct UTF-8
mapping_df.to_csv(output_csv, index=False, encoding='utf-8-sig')

print(f"Extracted {len(mapping_df)} rows for the mapping table.")
