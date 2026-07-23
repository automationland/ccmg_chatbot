from langchain_core.tools import tool
from pydantic import BaseModel, Field

_BANK_ALIASES = {
    "mb": "mbbank",
    "vcb": "vietcombank",
    "tcb": "techcombank",
    "vtb": "vietinbank",
    "stb": "sacombank",
}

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
    loan_amount: float = Field(default=1000000000.0, description="Số tiền vay (VNĐ). Ví dụ: 1000000000")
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


def _resolve_rate(bank_name: str, interest_rate_annual: float) -> tuple[float, str]:
    """Trả về (applied_rate, bank_display_name)."""
    if not bank_name:
        return interest_rate_annual, ""

    normalized = bank_name.lower().replace(" ", "")
    normalized = _BANK_ALIASES.get(normalized, normalized)

    for b_key in sorted(VIETNAM_BANK_LOAN_RATES, key=len, reverse=True):
        candidates = {normalized, normalized.removesuffix("bank")}
        if normalized == b_key or b_key in candidates or any(
            c == b_key or b_key in c for c in candidates
        ):
            display = b_key.upper() + (
                "BANK" if "bank" not in b_key and b_key not in ["bidv", "hsbc", "uob"] else ""
            )
            # Chỉ override lãi suất khi người dùng chưa nhập cụ thể (dùng mức mặc định 8.5)
            rate = VIETNAM_BANK_LOAN_RATES[b_key] if interest_rate_annual == 8.5 else interest_rate_annual
            return rate, display

    return interest_rate_annual, bank_name.upper()


def _build_amortization_table(
    loan_amount: float,
    duration_months: int,
    rate_annual: float,
    interest_calc_method: str,
    principal_payment_freq: str,
) -> tuple[list[dict], float, float]:
    """
    Trả về (schedule, total_interest, total_payment).
    Mỗi phần tử schedule: {period, balance_open, principal, interest, total}.
    """
    r_m = (rate_annual / 100) / 12
    schedule = []

    if principal_payment_freq == "quarterly":
        num_quarters = duration_months // 3
        if num_quarters == 0:
            return [], 0.0, 0.0
        principal_per_period = loan_amount / num_quarters
    else:
        principal_per_period = loan_amount / duration_months

    total_interest = 0.0
    current_balance = loan_amount

    if interest_calc_method == "initial_balance":
        monthly_interest = loan_amount * r_m
        for month in range(1, duration_months + 1):
            balance_open = current_balance
            interest = monthly_interest
            principal = principal_per_period if principal_payment_freq == "monthly" else (
                principal_per_period if month % 3 == 0 else 0.0
            )
            total_interest += interest
            current_balance -= principal
            schedule.append({
                "period": month,
                "balance_open": balance_open,
                "principal": principal,
                "interest": interest,
                "total": principal + interest,
            })
    else:  # remaining_balance
        for month in range(1, duration_months + 1):
            balance_open = current_balance
            interest = current_balance * r_m
            total_interest += interest

            if principal_payment_freq == "quarterly":
                principal = principal_per_period if month % 3 == 0 else 0.0
            else:
                principal = principal_per_period

            current_balance -= principal
            schedule.append({
                "period": month,
                "balance_open": balance_open,
                "principal": principal,
                "interest": interest,
                "total": principal + interest,
            })

    total_payment = loan_amount + total_interest
    return schedule, total_interest, total_payment


def _fmt(value: float) -> str:
    return f"{value:,.0f}"


@tool("calculate_bank_interest", args_schema=InterestCalculatorInput)
def calculate_bank_interest(
    loan_amount: float,
    duration_months: int,
    interest_rate_annual: float,
    bank_name: str,
    interest_calc_method: str,
    principal_payment_freq: str,
) -> str:
    """Sử dụng công cụ này để tính toán lịch trả nợ chi tiết từng kỳ khi vay ngân hàng."""

    applied_rate, bank_display = _resolve_rate(bank_name, interest_rate_annual)

    if principal_payment_freq == "quarterly" and duration_months // 3 == 0:
        return "Thời gian vay quá ngắn để trả gốc hàng quý (phải >= 3 tháng)."

    schedule, total_interest, total_payment = _build_amortization_table(
        loan_amount, duration_months, applied_rate, interest_calc_method, principal_payment_freq
    )

    freq_label = "Kỳ (Tháng)" if principal_payment_freq == "monthly" else "Kỳ (Quý)"
    method_label = (
        "Dư nợ giảm dần" if interest_calc_method == "remaining_balance" else "Trả lãi chia đều / Dư nợ ban đầu"
    )

    lines = []
    lines.append("=" * 68)
    lines.append("           BẢNG KẾ HOẠCH TRẢ NỢ")
    lines.append("=" * 68)
    lines.append(f"  Khoản vay     : {_fmt(loan_amount)} VNĐ")
    lines.append(f"  Thời hạn      : {duration_months} tháng")
    lines.append(f"  Lãi suất      : {applied_rate}%/năm", )
    if bank_display:
        lines.append(f"  Ngân hàng     : {bank_display}")
    lines.append(f"  Phương thức   : {method_label}")
    lines.append("=" * 68)

    col = "{:>4} | {:>16} | {:>14} | {:>14} | {:>14}"
    lines.append(col.format("Kỳ", "Dư nợ đầu kỳ", "Gốc phải trả", "Lãi phải trả", "Gốc + Lãi"))
    lines.append("-" * 68)

    for row in schedule:
        if row["principal"] == 0.0 and principal_payment_freq == "quarterly":
            lines.append(col.format(
                row["period"],
                _fmt(row["balance_open"]) + " đ",
                "-",
                _fmt(row["interest"]) + " đ",
                _fmt(row["interest"]) + " đ",
            ))
        else:
            lines.append(col.format(
                row["period"],
                _fmt(row["balance_open"]) + " đ",
                _fmt(row["principal"]) + " đ",
                _fmt(row["interest"]) + " đ",
                _fmt(row["total"]) + " đ",
            ))

    lines.append("-" * 68)
    lines.append(f"{'TỔNG':>4} | {'':>16} | {'':>14} | {_fmt(total_interest) + ' đ':>14} | {_fmt(total_payment) + ' đ':>14}")
    lines.append("=" * 68)

    return "\n".join(lines)
