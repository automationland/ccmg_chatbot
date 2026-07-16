import pandas as pd
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

price_csv = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\Real_estate_prices_fixed.csv"
mapping_csv = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\KhuVuc_Xa_Mapping.csv"
final_out = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\Real_estate_prices_Final_Merged.csv"

# Load both datasets
prices_df = pd.read_csv(price_csv)
mapping_df = pd.read_csv(mapping_csv)

# To merge successfully, we need to normalize the ward names (lowercase, strip spaces)
prices_df['Tên_Phường_Xã_Norm'] = prices_df['Tên_Phường_Xã'].str.lower().str.strip()
mapping_df['Tên_xã_phường_mới_Norm'] = mapping_df['Tên_xã_phường_mới'].str.lower().str.strip()

# Do the merge
merged_df = pd.merge(
    prices_df, 
    mapping_df, 
    left_on='Tên_Phường_Xã_Norm', 
    right_on='Tên_xã_phường_mới_Norm', 
    how='left'
)

# Clean up redundant columns
merged_df.drop(columns=['Tên_Phường_Xã_Norm', 'Tên_xã_phường_mới_Norm', 'Tên_xã_phường_mới'], inplace=True)

# Rearrange columns logically
columns_order = [
    'Phụ_lục', 'Khu_Vực_Tương_Ứng', 'Tên_Phường_Xã', 'STT', 
    'Tên_đường', 'Đoạn_đường', 'Giá_đất_ở', 'Giá_đất_TM_DV', 'Giá_đất_SXKD', 'Trang'
]
merged_df = merged_df[columns_order]

# Save the final file
merged_df.to_csv(final_out, index=False, encoding='utf-8-sig')
print(f"Đã ghép thành công dữ liệu! Tổng số dòng: {len(merged_df)}")

# Check how many rows failed to match a Khu_Vực
unmapped = merged_df[merged_df['Khu_Vực_Tương_Ứng'].isna()]
print(f"Số dòng không map được Khu Vực: {len(unmapped)}")
if len(unmapped) > 0:
    print("Các Phường/Xã chưa map được:", unmapped['Tên_Phường_Xã'].unique())
