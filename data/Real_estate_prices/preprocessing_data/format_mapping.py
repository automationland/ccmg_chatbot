import pandas as pd
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

mapping_csv = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\Mapping_Table_KhuVuc.csv"
final_output = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\KhuVuc_Xa_Mapping.csv"

df = pd.read_csv(mapping_csv)

# Yêu cầu: "thay hết số thứ tự bằng khu vực tương ứng với số thứ tự đó"
# Bảng gốc: Tên_xã_mới | STT_Gốc | Khu_Vực
# Chúng ta sẽ bỏ cột STT đi, chỉ giữ Tên xã và Khu vực tương ứng, 
# đúng như ý người dùng "thay số thứ tự bằng khu vực".
final_df = df[['Tên_xã_mới', 'Khu_Vực']]
final_df.columns = ['Tên_xã_phường_mới', 'Khu_Vực_Tương_Ứng']

final_df.to_csv(final_output, index=False, encoding='utf-8-sig')
print(f"Đã lưu bảng mapping ({len(final_df)} dòng) vào {final_output}")
