import pdfplumber
import pandas as pd
import re
import sys

pdf_path = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\Real-estate-prices-TPHCM.pdf"
output_csv = r"d:\automation-land\ccmg_chatbot\data\Real_estate_prices\extracted_all_pages.csv"

all_data = []

print("Starting PDF extraction...")
try:
    with pdfplumber.open(pdf_path) as pdf:
        total_pages = len(pdf.pages)
        print(f"Total pages: {total_pages}")
        
        current_phu_luc = "Unknown"
        
        # We will parse all pages. To track progress, we print every 100 pages.
        for i, page in enumerate(pdf.pages):
            if i % 100 == 0:
                print(f"Processing page {i+1}/{total_pages}...")
                
            text = page.extract_text()
            if text:
                # Look for "Phụ lục I", "Phụ lục II", etc. in the first few lines of the page
                lines = text.split('\n')[:5]
                for line in lines:
                    if "Phụ lục" in line or "PHỤ LỤC" in line.upper():
                        current_phu_luc = line.strip()
                        break
            
            tables = page.extract_tables()
            if tables:
                for table in tables:
                    for row in table:
                        cleaned_row = [str(cell).replace('\n', ' ').strip() if cell else '' for cell in row]
                        if any(cleaned_row):
                            # Append Phu luc and Page number
                            cleaned_row.extend([current_phu_luc, f"Page {i+1}"])
                            all_data.append(cleaned_row)

    print(f"Extraction complete. Total rows: {len(all_data)}")
    
    # The max columns should be around 7 + 2 = 9
    max_cols = max(len(r) for r in all_data) if all_data else 0
    columns = [f"Col_{i}" for i in range(max_cols-2)] + ["Phụ_lục", "Trang"]
    
    # Pad rows that are too short
    padded_data = []
    for row in all_data:
        while len(row) < max_cols:
            row.insert(-2, '') # insert before Phụ_lục
        padded_data.append(row[:max_cols])
        
    df = pd.DataFrame(padded_data, columns=columns)
    df.to_csv(output_csv, index=False, encoding='utf-8-sig')
    print(f"Saved successfully to {output_csv}")

except Exception as e:
    print(f"Error during extraction: {e}")
    sys.exit(1)
