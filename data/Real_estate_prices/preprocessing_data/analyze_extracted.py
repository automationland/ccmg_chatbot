import pandas as pd
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

csv_path = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\extracted_all_pages.csv"
df = pd.read_csv(csv_path)

print("Columns:", df.columns.tolist())
print(f"Shape: {df.shape}")
print("Unique 'Phụ_lục' values:", df['Phụ_lục'].unique()[:10])

print("\nSample Data:")
print(df.dropna(how='all').head(10))
