import re


_LAW_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("LCC2024", re.compile(
        r"(?:Luật\s+)?Công\s+chứng(?:\s*2024)?|LCC2024",
        re.IGNORECASE
    )),
    ("LKDBDS2023", re.compile(
        r"(?:Luật\s+)?(?:[Kk]inh\s+doanh\s+[Bb]ất\s+động\s+sản|KDBĐS|KDBDS)(?:\s*2023)?|LKDBDS(?:\s*2023)?",
        re.IGNORECASE
    )),
    ("LNO2023", re.compile(
        r"(?:Luật\s+)?[Nn]hà\s+ở(?:\s*2023)?|LNO2023",
        re.IGNORECASE
    )),
    ("LDD2024-SDBS", re.compile(
        r"(?:Luật\s+)?[Đđ]ất\s+đai(?:\s*2024)?(?:\s*[,;-]?\s*(?:sửa\s*đổi|bổ\s*sung|sửa\s*đổi,\s*bổ\s*sung))+"
        r"|LDD2024[-_]SDBS",
        re.IGNORECASE
    )),
    ("LDD2024", re.compile(
        r"(?:Luật\s+)?[Đđ]ất\s+đai(?:\s*2024)?|LDD2024",
        re.IGNORECASE
    )),
    ("LDS2015", re.compile(
        r"(?:Bộ\s+luật\s+|[Ll]uật\s+)[Dd]ân\s+sự(?:\s*2015)?|LDS2015",
        re.IGNORECASE
    )),
    ("LDT2025", re.compile(
        r"(?:Luật\s+)?[Đđ]ầu\s+tư(?:\s*2025)?|LDT\b|LDT2025",
        re.IGNORECASE
    )),
    ("LXD2025", re.compile(
        r"(?:Luật\s+)?[Xx]ây\s+dựng\s*(?:năm\s*)?2025|LXD2025",
        re.IGNORECASE
    )),
    ("LXD2014", re.compile(
        r"(?:Luật\s+)?[Xx]ây\s+dựng(?:\s*2014)?|LXD2014",
        re.IGNORECASE
    )),
    ("LCRT2022", re.compile(
        r"(?:Luật\s+)?[Pp]hòng(?:\s*,)?\s*chống\s+rửa\s+tiền(?:\s*2022)?|LCRT2022",
        re.IGNORECASE
    )),
    ("LTHUETNCN-SDBS", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+[Tt]hu\s+nhập\s+cá\s+nhân(?:\s*[,;-]?\s*(?:sửa\s*đổi|bổ\s*sung|sửa\s*đổi,\s*bổ\s*sung))+"
        r"|LTHUETNCN[-_]SDBS",
        re.IGNORECASE
    )),
    ("LTHUETNCN2024", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+[Tt]hu\s+nhập\s+cá\s+nhân(?:\s*20\d\d)?|LTHUETNCN(?:2024|2007)?",
        re.IGNORECASE
    )),
    ("LTHUETNDN2025", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+[Tt]hu\s+nhập\s+doanh\s+nghiệp|LTHUETNDN(?:2025)?",
        re.IGNORECASE
    )),
    # Requires "Luật": bare "doanh nghiệp" appears in many KDBĐS questions and law_id is a hard lookup filter
    ("LDN2022", re.compile(
        r"Luật\s+[Dd]oanh\s+nghiệp(?:\s*20(?:20|22))?|LDN2022",
        re.IGNORECASE
    )),
    ("LHNGD2014", re.compile(
        r"(?:Luật\s+)?[Hh]ôn\s+nhân\s+(?:và\s+)?gia\s+đình(?:\s*2014)?|LHNGD2014",
        re.IGNORECASE
    )),
    ("LTHUE-SDBS", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+sửa\s*đổi\s*bổ\s*sung|LTHUE[-_]SDBS",
        re.IGNORECASE
    )),
    ("LTHUEGTGT2024", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+[Gg]iá\s+trị\s+gia\s+tăng(?:\s*2024)?|LTHUEGTGT2024",
        re.IGNORECASE
    )),
    ("LTHUESDDPHINONGNGHIEP2024", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+sử\s+dụng\s+đất\s+phi\s+nông\s+nghiệp(?:\s*2024)?|LTHUESDDPHINONGNGHIEP2024",
        re.IGNORECASE
    )),
    ("LTHUESDDNONGNGHIEP1993", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+sử\s+dụng\s+đất\s+nông\s+nghiệp(?:\s*1993)?|LTHUESDDNONGNGHIEP1993",
        re.IGNORECASE
    )),
]

_GREETING_PATTERNS = re.compile(
    r"^(xin\s+chào|chào|hello|hi|hey|xin\s+lỗi|cảm\s+ơn|thanks|thank\s+you"
    r"|bạn\s+(là\s+)?ai|bạn\s+tên\s+gì|giới\s+thiệu"
    r"|help|hướng\s+dẫn|bạn\s+làm\s+được\s+gì"
    r"|ok|oke|ừ|vâng|dạ|được)\b",
    re.IGNORECASE,
)

_LEGAL_KEYWORDS = re.compile(
    r"(?:lu[aâậ]t|[dđ]i[eêề]u|kho[aả]n|[dđ]i[eể]m|ngh[iị]\s*[dđ][iị]nh|th[oô]ng\s*t[uư]"
    r"|b[aấ]t\s*[dđ][oộ]ng\s*s[aả]n|[dđ][aấ]t\s*[dđ]ai"
    r"|nh[aà]\s*[oở]|x[aâ]y\s*d[uự]ng|m[oô]i\s*gi[oớ]i|kinh\s*doanh|thu[eế]|d[aâ]n\s*s[uự]|[dđ][aầ]u\s*t[uư]"
    r"|r[uử]a\s*ti[eề]n|ch[uứ]ng\s*ch[iỉ]|h[aà]nh\s*ngh[eề]|ccmg|s[aá]t\s*h[aạ]ch|[oô]n\s*thi"
    r"|quy[eề]n\s*s[uử]\s*d[uụ]ng|s[oở]\s*h[uữ]u|chuy[eể]n\s*nh[uượ]ng|cho\s*thu[eê]|th[eế]\s*ch[aấ]p"
    r"|gi[aấ]y\s*ch[uứ]ng\s*nh[aậ]n|quy\s*ho[aạ]ch|b[oồ]i\s*th[uườ]ng|gi[aả]i\s*ph[oó]ng|t[aá]i\s*[dđ][iị]nh\s*c[uư]"
    r"|[dđ][aă]ng\s*k[yý]|c[aấ]p\s*ph[eé]p|h[oợ]p\s*[dđ][oồ]ng|giao\s*d[iị]ch|c[oô]ng\s*ch[uứ]ng"
    r"|s[aà]n\s*giao\s*d[iị]ch|d[uự]\s*[aá]n|ph[aâ]n\s*l[oô]|t[aá]ch\s*th[uử]a"
    r"|tr[aắ]c\s*nghi[eệ]m|c[aâ]u\s*h[oỏ]i\s*thi|[dđ][eề]\s*thi|[dđ][aá]p\s*[aá]n"
    r"|b[aả]ng\s*gi[aá]\s*[dđ][aấ]t|gi[aá]\s*[dđ][aấ]t|[dđ][iị]nh\s*gi[aá]|thu\s*h[oồ]i"
    r"|ph[aá]p\s*lu[aậ]t|ph[aá]p\s*l[yý]|quy\s*[dđ][iị]nh|v[aă]n\s*b[aả]n"
    r"|t[oổ]\s*ch[uứ]c|c[aá]\s*nh[aâ]n|doanh\s*nghi[eệ]p|ng[uườ]i\s*n[uướ]c\s*ngo[aà]i"
    r"|th[uừ]a\s*k[eế]|di\s*ch[uú]c|t[aặ]ng\s*cho|mua\s*b[aá]n"
    r"|ban\s*h[aà]nh|[aá]p\s*d[uụ]ng|th[oờ]i\s*gian|hi[eệ]u\s*l[uực]|th[oờ]i\s*h[aạ]n"
    r"|th[uủ]\s*t[uục]|h[oồ]\s*s[oơ]|tr[aá]ch\s*nhi[eệ]m|ngh[iĩ]a\s*v[uụ]"
    r"|LKDBDS|LNO|LDD|LDS|LDT|LXD|LCRT|LTHUE"
    r"|[dđ][oộ]ng\s*s[aả]n|t[aà]i\s*s[aả]n)",
    re.IGNORECASE,
)

_QA_OPTION_PATTERN = re.compile(
    r'\b([A-ZĐ])[\.\)]\s+(?:\S)',
    re.IGNORECASE,
)

# Options pasted from exam UIs as "A\nCó, ..." — newlines are collapsed by _sanitize_query,
# so they arrive as a standalone capital letter: "... không? A Có, ... B Không."
_QA_BARE_OPTION_PATTERN = re.compile(r'(?<!\S)([A-D])\s+(?=\S)')

_FOLLOWUP_REF_PATTERNS = re.compile(
    r"\b("
    r"nó|đó|này|kia|ấy|như vậy|vậy|trên|dưới|tiếp theo|còn lại|thế còn|"
    r"ý trước|nội dung trên|quy định này|trường hợp này|trường hợp đó|"
    r"họ|ông ấy|bà ấy|việc đó|điều đó|"
    r"^còn|thì sao|rõ hơn|chi tiết hơn|cụ thể hơn|ý thứ|ví dụ"
    r")\b",
    re.IGNORECASE,
)

# "Nãy tôi hỏi gì", "tôi vừa mới hỏi gì", "câu trước đó" — applied on accent-folded text
_HISTORY_RECALL_PATTERNS = re.compile(
    r"(?:\b(?:toi|minh|em|tui)\s+(?:(?:vua|moi|da|nay|luc\s*nay|truoc\s*do)\s+)*hoi"
    r"\s+(?:gi|cai\s*gi|nhung\s*gi|ve\s*gi|nhung\s*cau\s*nao)"
    r"|\bcau\s+(?:hoi\s+)?(?:truoc|vua\s*roi|luc\s*nay|nay)\b)",
    re.IGNORECASE,
)

_FINANCIAL_CALC_PATTERNS = re.compile(
    # Money amounts alone ("100 triệu", "2 tỷ") are common in legal/tax questions — not a loan signal
    r"(?:lai\s*suat|khoan\s*vay|tien\s*lai|tra\s*gop|du\s*no|tinh\s*lai|lai\s*vay"
    r"|vay\s+\d)",
    re.IGNORECASE,
)

_MATERIAL_CALC_PATTERNS = re.compile(
    r"(?:du\s*tru\s*vat\s*tu|vat\s*tu|bao\s*nhieu\s*(?:vien\s*)?gach"
    r"|lat\s*gach|gach\s*\d{2,3}\s*[x×]\s*\d{2,3}|son\s*tuong"
    r"|dien\s*tich\s*(?:phong|san|tuong)|phong\s+\d+(?:[\.,]\d+)?\s*m?\s*[x×])",
    re.IGNORECASE,
)

_LAND_PRICE_PATTERNS = re.compile(
    r"(?:bảng\s*giá\s*đất|giá\s*đất|tra\s*cứu\s*giá"
    r"|đất\s*ở|thương\s*mại\s*dịch\s*vụ|sản\s*xuất\s*kinh\s*doanh"
    r"|đoạn\s*đường|phường|xã|khu\s*vực\s*[iv]+)",
    re.IGNORECASE,
)

# Overview intent — applied on accent-folded text (see _fold_for_intent)
_OVERVIEW_PATTERNS = re.compile(
    r"(?:\btu\s*van\b|tong\s*quan|khai\s*quat|gioi\s*thieu|tim\s*hieu"
    r"|(?:nhung|cac)\s+(?:bo\s+)?luat\b|nhung\s+van\s*ban\s+(?:nao|gi)"
    r"|can\s+(?:nam|biet)\s+(?:nhung\s+)?(?:gi|luat)"
    r"|^(?:bo\s+)?luat[^?.]{0,40}(?:gom|bao\s*gom|co)\s+(?:nhung\s+)?(?:gi|noi\s*dung|chuong)"
    r"|noi\s*dung\s*chinh)",
    re.IGNORECASE,
)

# Signals of a specific question — these stay on the concept/lookup path
_SPECIFIC_SIGNALS = re.compile(
    r"(?:dieu\s+\d|khoan\s+\d|bao\s*nhieu|bao\s*lau|dieu\s*kien|thu\s*tuc|ho\s*so"
    r"|thoi\s*han|muc\s*phat|xu\s*phat|thue\s*suat|ty\s*le|%|quyen\s+(?:gi|va|cua)|nghia\s*vu"
    r"|co\s+duoc|duoc\s+(?:phep|khong)|co\s+phai|phai\s+lam\s+gi|truong\s*hop)",
    re.IGNORECASE,
)

# _LAW_PATTERNS ids that differ from law_id stored in Qdrant (None = skip in overview)
_OVERVIEW_LAW_ID_ALIASES = {
    "LDD2024-SDBS": "LDD2024",
    "LTHUETNCN-SDBS": "LTHUETNCN2024",
    "LTHUE-SDBS": None,
}

# Topic → laws (Qdrant law_id). No topic matched → _OVERVIEW_DEFAULT_LAWS.
# Matched on accented text: folded text is ambiguous ("bắt đầu từ" → "dau tu").
_OVERVIEW_TOPICS: list[tuple[re.Pattern, list[str]]] = [
    (re.compile(r"thuế", re.IGNORECASE), ["LTHUETNCN2024", "LTHUETNDN2025", "LTHUEGTGT2024", "LTHUESDDPHINONGNGHIEP2024"]),
    (re.compile(r"đất\s+đai|quyền\s+sử\s+dụng\s+đất", re.IGNORECASE), ["LDD2024"]),
    (re.compile(r"nhà\s+ở", re.IGNORECASE), ["LNO2023"]),
    (re.compile(r"môi\s+giới", re.IGNORECASE), ["LKDBDS2023", "LNO2023", "LDD2024", "LDS2015"]),
    (re.compile(r"kinh\s+doanh", re.IGNORECASE), ["LKDBDS2023"]),
    (re.compile(r"xây\s+dựng", re.IGNORECASE), ["LXD2014"]),
    (re.compile(r"đầu\s+tư", re.IGNORECASE), ["LDT2025"]),
    (re.compile(r"rửa\s+tiền", re.IGNORECASE), ["LCRT2022"]),
    (re.compile(r"công\s+chứng", re.IGNORECASE), ["LCC2024"]),
]
_OVERVIEW_DEFAULT_LAWS = ["LKDBDS2023", "LNO2023", "LDD2024", "LDS2015"]
_OVERVIEW_MAX_LAWS = 6

_EMOJI_PATTERN = re.compile(
    r'[\U0001F600-\U0001F64F'
    r'\U0001F300-\U0001F5FF'
    r'\U0001F680-\U0001F6FF'
    r'\U0001F1E0-\U0001F1FF'
    r'\U00002702-\U000027B0'
    r'\U0001F900-\U0001F9FF'
    r'\U0001FA00-\U0001FA6F'
    r'\U0001FA70-\U0001FAFF'
    r'\U00002600-\U000026FF'
    r'\U0001F700-\U0001F77F]',
    re.UNICODE
)
_ZERO_WIDTH_PATTERN = re.compile(r'[\u200b\u200c\u200d\u200e\u200f\ufeff\u00ad]')
_MULTI_WHITESPACE_PATTERN = re.compile(r'\s+')
_REPEATED_PUNCT_PATTERN = re.compile(r'([.?!,;:])\1+')
