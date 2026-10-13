from langchain_core.tools import tool
from pydantic import BaseModel, Field

# Bảng lãi suất cho vay tham khảo của các ngân hàng tại Việt Nam (%/năm)
VIETNAM_BANK_LOAN_RATES = {
    "vietcombank": 7.5,
    "techcombank": 8.0,
    "bidv": 7.3,
    "agribank": 7.0,
    "vietinbank": 7.5,
    "mbbank": 8.5,
    "acb": 8.5,
    "sacombank": 8.9,
    "vpbank": 9.5,
    "tpbank": 8.5,
    "vib": 8.7,
    "ocb": 8.5,
    "hdbank": 8.9,
    "shb": 8.5,
    "seabank": 8.5,
    "msb": 8.5,
    "lpbank": 8.0,
    "lienviet": 8.0,
    "eximbank": 8.0,
    "nama": 8.5,
    "shinhan": 6.8,
    "standardchartered": 6.5,
    "hsbc": 7.0,
    "uob": 7.5,
    "woori": 7.2
}

class InterestCalculatorInput(BaseModel):
    loan_amount: float = Field(default=1000000000.0, description="Số tiền vay (bằng VNĐ hoặc USD). Ví dụ: 1000000000")
    duration_months: int = Field(default=12, description="Thời gian vay tính bằng số tháng. Ví dụ: 5 năm thì truyền vào 60")
    interest_rate_annual: float = Field(default=8.5, description="Lãi suất hàng năm (%). Bỏ qua nếu có tên ngân hàng.")
    bank_name: str = Field(
        default="", 
        description="Tên ngân hàng nếu người dùng đề cập (vd: Vietcombank, MBBank, BIDV...). Nếu có tên, tool sẽ tự động lấy lãi suất của ngân hàng đó."
    )
    interest_calc_method: str = Field(
        default="remaining_balance", 
        description="Cách tính lãi: 'remaining_balance' (Dư nợ giảm dần) hoặc 'initial_balance' (Dư nợ ban đầu/Trả lãi chia đều)."
    )
    principal_payment_freq: str = Field(
        default="monthly", 
        description="Tần suất trả nợ gốc: 'monthly' (hàng tháng) hoặc 'quarterly' (hàng quý)."
    )

@tool("calculate_bank_interest", args_schema=InterestCalculatorInput)
def calculate_bank_interest(
    loan_amount: float, 
    duration_months: int, 
    interest_rate_annual: float, 
    bank_name: str,
    interest_calc_method: str,
    principal_payment_freq: str
) -> str:
    """Sử dụng công cụ này để tính toán số tiền gốc, tiền lãi và tổng tiền phải trả hàng tháng khi vay ngân hàng với nhiều loại hình khác nhau."""
    
    # Tra cứu lãi suất nếu có tên ngân hàng
    applied_rate = interest_rate_annual
    bank_note = ""

    if bank_name:
        normalized_name = bank_name.lower().replace(" ", "").replace("bank", "")
        found_rate = None
        found_bank = ""

        # 1. Exact match first (e.g. 'mb' matches 'mbbank')
        for b_key, b_rate in VIETNAM_BANK_LOAN_RATES.items():
            b_norm = b_key.replace("bank", "")
            if normalized_name == b_norm or normalized_name == b_key:
                found_rate = b_rate
                found_bank = b_key.upper()
                break

        # 2. Prefix / substring match only if exact match not found
        if not found_bank:
            for b_key, b_rate in VIETNAM_BANK_LOAN_RATES.items():
                b_norm = b_key.replace("bank", "")
                if b_key.startswith(normalized_name) or b_norm.startswith(normalized_name):
                    found_rate = b_rate
                    found_bank = b_key.upper()
                    break

        if found_bank:
            if not found_bank.endswith("BANK") and found_bank not in ["BIDV", "HSBC", "UOB"]:
                found_bank += "BANK"

            if interest_rate_annual > 0 and interest_rate_annual != 8.5:
                applied_rate = interest_rate_annual
                bank_note = f"\n- Ngân hàng áp dụng: {found_bank} (Lãi suất áp dụng: {applied_rate:.1f}%/năm)"
            else:
                applied_rate = found_rate
                bank_note = f"\n- Ngân hàng áp dụng: {found_bank} (Lãi suất vay tham khảo: {applied_rate:.1f}%/năm)"
        else:
            bank_note = f"\n- Không tìm thấy dữ liệu lãi suất cho '{bank_name}', sử dụng mức mặc định: {applied_rate:.1f}%/năm"
    else:
        bank_note = f"\n- Lãi suất áp dụng: {applied_rate:.1f}%/năm"

    interest_rate_monthly = (applied_rate / 100) / 12
    
    # Tính tiền gốc
    if principal_payment_freq == "quarterly":
        # Trả gốc hàng quý (3 tháng/lần)
        num_quarters = duration_months // 3
        if num_quarters == 0: return "Thời gian vay quá ngắn để trả gốc hàng quý (phải >= 3 tháng)."
        principal_per_period = loan_amount / num_quarters
    else:
        # Trả gốc hàng tháng
        principal_per_period = loan_amount / duration_months
    
    # Dư nợ ban đầu (Trả lãi chia đều)
    if interest_calc_method == "initial_balance":
        monthly_interest = loan_amount * interest_rate_monthly
        total_interest = monthly_interest * duration_months
        total_payment = loan_amount + total_interest
        
        return (f"KẾT QUẢ TÍNH LÃI (Trả lãi chia đều / Dư nợ ban đầu):{bank_note}\n"
                f"- Tiền lãi mỗi tháng: {monthly_interest:,.0f} VNĐ\n"
                f"- Tiền gốc mỗi kỳ ({'tháng' if principal_payment_freq=='monthly' else 'quý'}): {principal_per_period:,.0f} VNĐ\n"
                f"- Tổng lãi phải trả: {total_interest:,.0f} VNĐ\n"
                f"- Tổng số tiền phải trả: {total_payment:,.0f} VNĐ")
                
    # Dư nợ giảm dần
    elif interest_calc_method == "remaining_balance":
        total_interest = 0
        current_balance = loan_amount
        first_month_interest = current_balance * interest_rate_monthly
        
        for month in range(1, duration_months + 1):
            # Tính lãi dựa trên dư nợ còn lại (tính hàng tháng)
            monthly_interest = current_balance * interest_rate_monthly
            total_interest += monthly_interest
            
            # Trừ nợ gốc tùy theo tần suất
            if principal_payment_freq == "quarterly" and month % 3 == 0:
                current_balance -= principal_per_period
            elif principal_payment_freq == "monthly":
                current_balance -= principal_per_period
                
        total_payment = loan_amount + total_interest
        freq_text = "tháng" if principal_payment_freq == "monthly" else "quý"
        
        return (f"KẾT QUẢ TÍNH LÃI (Dư nợ giảm dần - Vốn trả hàng {freq_text}):{bank_note}\n"
                f"- Tháng đầu tiên đóng tiền lãi: {first_month_interest:,.0f} VNĐ\n"
                f"- Tiền gốc trả mỗi {freq_text}: {principal_per_period:,.0f} VNĐ\n"
                f"- Số tiền đóng sẽ giảm dần các tháng sau.\n"
                f"- Tổng lãi phải trả: {total_interest:,.0f} VNĐ\n"
                f"- Tổng số tiền phải trả: {total_payment:,.0f} VNĐ")
    
    return "Cách tính lãi không hợp lệ."
