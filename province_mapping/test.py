"""
test_data_structure.py
======================
Kiểm tra cấu trúc data OLD (3 cấp: Tỉnh→Huyện→Xã) và NEW (2 cấp: Tỉnh→Xã)
trước khi import vào MongoDB.

Không cần cài thêm gì — chỉ dùng Python thuần.

Cách chạy:
    python test_data_structure.py

Cấu trúc thư mục mong đợi:
    ./new_data/mongo_data_vn_unit.json
    ./new_data/mongo_data_administrative_units.json
    ./new_data/mongo_data_administrative_regions.json
    ./old_data/mongo_data_vn_unit.json
    ./old_data/mongo_data_administrative_units.json
    ./old_data/mongo_data_administrative_regions.json

Sửa PATH bên dưới nếu cấu trúc thư mục khác.
"""

import json
import os
from collections import Counter

# ============================================================
# CẤU HÌNH ĐƯỜNG DẪN
# ============================================================
NEW_DATA = {
    "vn_unit":   "new_data/mongo_data_vn_unit.json",
    "adm_units": "new_data/administrative_units.json",
    "regions":   "new_data/administrative_regions.json",
}
OLD_DATA = {
    "vn_unit":   "old_data/mongo_data_vn_unit.json",
    "adm_units": "old_data/administrative_units.json",
    "regions":   "old_data/administrative_regions.json",
}
MAPPING_FILE = "old_units_hierarchy.json"

# ============================================================
# HELPERS
# ============================================================

def load_json(path):
    if not os.path.exists(path):
        print(f"  ⚠️  File không tồn tại: {path}")
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def hr(title=""):
    print("\n" + "=" * 65)
    if title:
        print(f"  {title}")
        print("=" * 65)

def ok(msg):   print(f"  ✅ {msg}")
def warn(msg): print(f"  ⚠️  {msg}")
def info(msg): print(f"  ℹ️  {msg}")
def err(msg):  print(f"  ❌ {msg}")

def load_unit_labels(path):
    data = load_json(path)
    if not data:
        return {}
    return {u["Id"]: u.get("ShortName", f"Id={u['Id']}") for u in data}

# ============================================================
# TEST NEW DATA — 2 cấp: Province → Wards[]
# ============================================================

def test_new_data(files):
    hr("NEW DATA — Cấu trúc 2 cấp (Tỉnh → Xã/Phường)")

    unit_labels = load_unit_labels(files["adm_units"])
    data = load_json(files["vn_unit"])
    if data is None:
        return None

    if not isinstance(data, list):
        err(f"Root phải là Array, nhưng là: {type(data).__name__}")
        return None

    ok(f"Root là Array — {len(data)} documents")
    provinces = [d for d in data if d.get("Type") == "province"]
    info(f"Province documents: {len(provinces)}")

    has_district = [p for p in provinces if "District" in p]
    if has_district:
        warn(f"{len(has_district)} tỉnh vẫn còn field 'District' trong new data!")
    else:
        ok("Không có District — đúng cấu trúc 2 cấp")

    all_wards = []
    for p in provinces:
        for w in p.get("Wards") or []:
            all_wards.append({"_province_code": p["Code"], "_province_name": p["Name"], **w})

    ok(f"Tổng wards: {len(all_wards)}")

    print("\n  [Fields tỉnh]")
    for field in ["Code", "Name", "FullName", "CodeName", "AdministrativeUnitId"]:
        missing = [p["Code"] for p in provinces if field not in p]
        err(f"Field '{field}' thiếu: {missing}") if missing else ok(f"'{field}' — đầy đủ")

    print("\n  [Fields ward]")
    for field in ["Code", "Name", "FullName", "CodeName", "ProvinceCode", "AdministrativeUnitId"]:
        missing = [w["Code"] for w in all_wards if field not in w]
        err(f"Field '{field}' thiếu ở {len(missing)} wards") if missing else ok(f"'{field}' — đầy đủ ({len(all_wards)} wards)")

    print("\n  [Kiểm tra không còn DistrictCode trong new wards]")
    has_dc = [w["Code"] for w in all_wards if "DistrictCode" in w]
    warn(f"{len(has_dc)} wards vẫn còn DistrictCode — nên xóa trước khi import") if has_dc else ok("Không có DistrictCode — đúng cấu trúc mới")

    print("\n  [Code format & duplicate]")
    p_codes = [p["Code"] for p in provinces]
    w_codes = [w["Code"] for w in all_wards]
    ok(f"Province Code string — ví dụ: {p_codes[:5]}") if all(isinstance(c, str) for c in p_codes) else err("Province Code không phải string!")
    ok(f"Ward Code string — ví dụ: {w_codes[:5]}") if all(isinstance(c, str) for c in w_codes) else err("Ward Code không phải string!")
    dup_p = [c for c, n in Counter(p_codes).items() if n > 1]
    dup_w = [c for c, n in Counter(w_codes).items() if n > 1]
    err(f"Province Code duplicate: {dup_p}") if dup_p else ok(f"Province Code unique — {len(p_codes)} tỉnh")
    err(f"Ward Code duplicate: {dup_w[:5]}") if dup_w else ok(f"Ward Code unique — {len(w_codes)} wards")

    print("\n  [AdministrativeUnitId breakdown — wards]")
    for uid, cnt in sorted(Counter(w["AdministrativeUnitId"] for w in all_wards).items()):
        label = unit_labels.get(uid, f"Id={uid}")
        info(f"  UnitId={uid} ({label}): {cnt} wards")

    valid_new_ward_ids = {3, 4, 5}
    invalid_unit = [w["Code"] for w in all_wards if w["AdministrativeUnitId"] not in valid_new_ward_ids]
    warn(f"{len(invalid_unit)} wards có UnitId ngoài {valid_new_ward_ids}: {invalid_unit[:5]}") if invalid_unit else ok("Tất cả wards có UnitId hợp lệ (3=Phường, 4=Xã, 5=Đặc khu)")

    return {"provinces": provinces, "wards": all_wards, "province_codes": set(p_codes)}


# ============================================================
# TEST OLD DATA — 3 cấp: Province → District[] → Ward[]
# ============================================================

def test_old_data(files):
    hr("OLD DATA — Cấu trúc 3 cấp (Tỉnh → Huyện → Xã/Phường)")

    unit_labels = load_unit_labels(files["adm_units"])
    data = load_json(files["vn_unit"])
    if data is None:
        return None

    if not isinstance(data, list):
        err(f"Root phải là Array, nhưng là: {type(data).__name__}")
        return None

    ok(f"Root là Array — {len(data)} documents")
    provinces = [d for d in data if d.get("Type") == "province"]
    info(f"Province documents: {len(provinces)}")

    all_districts = []
    for p in provinces:
        for d in p.get("District") or []:
            all_districts.append({"_province_code": p["Code"], "_province_name": p["Name"], **d})

    all_wards = []
    for d in all_districts:
        for w in d.get("Ward") or []:
            all_wards.append({
                "_province_code": d["_province_code"],
                "_province_name": d["_province_name"],
                "_district_code": d["Code"],
                "_district_name": d["Name"],
                **w
            })

    ok(f"Tổng districts: {len(all_districts)}")
    ok(f"Tổng wards: {len(all_wards)}")

    print("\n  [Fields tỉnh]")
    for field in ["Code", "Name", "FullName", "CodeName", "AdministrativeUnitId", "AdministrativeRegionId"]:
        missing = [p["Code"] for p in provinces if field not in p]
        err(f"Field '{field}' thiếu: {missing}") if missing else ok(f"'{field}' — đầy đủ")

    print("\n  [Fields district]")
    for field in ["Code", "Name", "FullName", "CodeName", "ProvinceCode", "AdministrativeUnitId"]:
        missing = [d["Code"] for d in all_districts if field not in d]
        err(f"Field '{field}' thiếu ở {len(missing)} districts") if missing else ok(f"'{field}' — đầy đủ ({len(all_districts)} districts)")

    print("\n  [Fields ward]")
    for field in ["Code", "Name", "FullName", "CodeName", "DistrictCode", "AdministrativeUnitId"]:
        missing = [w["Code"] for w in all_wards if field not in w]
        err(f"Field '{field}' thiếu ở {len(missing)} wards") if missing else ok(f"'{field}' — đầy đủ ({len(all_wards)} wards)")

    print("\n  [Code format & duplicate]")
    p_codes = [p["Code"] for p in provinces]
    d_codes = [d["Code"] for d in all_districts]
    w_codes = [w["Code"] for w in all_wards]
    ok(f"Province Code — ví dụ: {p_codes[:5]}") if all(isinstance(c, str) for c in p_codes) else err("Province Code không phải string!")
    ok(f"District Code — ví dụ: {d_codes[:5]}") if all(isinstance(c, str) for c in d_codes) else err("District Code không phải string!")
    ok(f"Ward Code — ví dụ: {w_codes[:5]}") if all(isinstance(c, str) for c in w_codes) else err("Ward Code không phải string!")
    dup_p = [c for c, n in Counter(p_codes).items() if n > 1]
    dup_d = [c for c, n in Counter(d_codes).items() if n > 1]
    dup_w = [c for c, n in Counter(w_codes).items() if n > 1]
    err(f"Province duplicate: {dup_p}") if dup_p else ok(f"Province unique — {len(p_codes)} tỉnh")
    err(f"District duplicate: {dup_d[:5]}") if dup_d else ok(f"District unique — {len(d_codes)} huyện")
    err(f"Ward duplicate: {dup_w[:5]}") if dup_w else ok(f"Ward unique — {len(w_codes)} wards")

    print("\n  [Referential integrity]")
    d_code_set = set(d_codes)
    p_code_set = set(p_codes)
    bad_w = [w["Code"] for w in all_wards if w.get("DistrictCode") not in d_code_set]
    bad_d = [d["Code"] for d in all_districts if d.get("ProvinceCode") not in p_code_set]
    err(f"{len(bad_w)} wards → DistrictCode không hợp lệ: {bad_w[:5]}") if bad_w else ok("Tất cả wards → district hợp lệ")
    err(f"{len(bad_d)} districts → ProvinceCode không hợp lệ: {bad_d[:5]}") if bad_d else ok("Tất cả districts → province hợp lệ")

    print("\n  [AdministrativeUnitId breakdown — districts]")
    for uid, cnt in sorted(Counter(d["AdministrativeUnitId"] for d in all_districts).items()):
        label = unit_labels.get(uid, f"Id={uid}")
        info(f"  UnitId={uid} ({label}): {cnt} districts")

    print("\n  [AdministrativeUnitId breakdown — wards]")
    for uid, cnt in sorted(Counter(w["AdministrativeUnitId"] for w in all_wards).items()):
        label = unit_labels.get(uid, f"Id={uid}")
        info(f"  UnitId={uid} ({label}): {cnt} wards")

    return {
        "provinces": provinces, "districts": all_districts, "wards": all_wards,
        "province_codes": set(p_codes), "district_codes": set(d_codes),
    }


# ============================================================
# SO SÁNH OLD vs NEW
# ============================================================

def test_compare(old, new):
    hr("SO SÁNH OLD vs NEW DATA")

    if not old or not new:
        warn("Thiếu data để so sánh")
        return

    old_p_codes = {p["Code"] for p in old["provinces"]}
    new_p_codes = {p["Code"] for p in new["provinces"]}

    info(f"Số tỉnh OLD: {len(old_p_codes)}")
    info(f"Số tỉnh NEW: {len(new_p_codes)}")
    info(f"Số districts OLD: {len(old['districts'])}")
    info(f"Số wards OLD: {len(old['wards'])}")
    info(f"Số wards NEW: {len(new['wards'])}")

    kept    = old_p_codes & new_p_codes
    removed = old_p_codes - new_p_codes
    added   = new_p_codes - old_p_codes

    print()
    ok(f"Province Code giữ nguyên old→new: {len(kept)} tỉnh")
    warn(f"Province Code bị xóa (chỉ trong old): {sorted(removed)}") if removed else None
    info(f"Province Code mới (chỉ trong new): {sorted(added)}") if added else None

    # Tỉnh cùng Code nhưng đổi tên
    old_name = {p["Code"]: p["Name"] for p in old["provinces"]}
    new_name = {p["Code"]: p["Name"] for p in new["provinces"]}
    renamed  = [(c, old_name[c], new_name[c]) for c in kept if old_name[c] != new_name[c]]
    if renamed:
        warn(f"Tỉnh cùng Code nhưng đổi tên ({len(renamed)}):")
        for code, on, nn in renamed:
            print(f"    [{code}] '{on}' → '{nn}'")
    else:
        ok("Tỉnh giữ nguyên Code đều giữ nguyên tên")

    # Ward overlap
    old_w = {w["Code"] for w in old["wards"]}
    new_w = {w["Code"] for w in new["wards"]}
    overlap = old_w & new_w
    removed_w = old_w - new_w
    added_w   = new_w - old_w

    print()
    ok(f"Ward Code giữ nguyên old→new: {len(overlap)}")
    info(f"Ward Code bị xóa (chỉ trong old): {len(removed_w)}")
    info(f"Ward Code mới (chỉ trong new): {len(added_w)}")
    info(f"  → {len(overlap)} wards có thể map trực tiếp bằng Code")
    info(f"  → {len(removed_w)} wards cũ cần map theo CodeName hoặc thủ công")

    # Match theo CodeName
    old_cn = {w["CodeName"] for w in old["wards"]}
    new_cn = {w["CodeName"] for w in new["wards"]}
    cn_overlap = old_cn & new_cn
    total_old  = len(old_w)
    pct = len(cn_overlap) * 100 // total_old if total_old else 0
    info(f"Ward CodeName match old↔new: {len(cn_overlap)} / {total_old} ({pct}%)")


# ============================================================
# KIỂM TRA FILE MAPPING
# ============================================================

def test_mapping(mapping_path, old, new):
    hr("KIỂM TRA MAPPING (old_units_hierarchy.json)")
    
    mapping_data = load_json(mapping_path)
    if not mapping_data:
        err("Không tìm thấy file mapping")
        return
        
    ok(f"Đã load mapping — {len(mapping_data)} documents")
    
    map_p_codes = set()
    map_d_codes = set()
    map_w_codes = set()
    
    map_p_names = set()
    map_d_names = set()
    map_w_names = set()
    
    for p in mapping_data:
        map_p_codes.add(str(p["code"]).zfill(2))
        map_p_names.add(p["name"])
        for d in p.get("districts") or []:
            map_d_codes.add(str(d["code"]).zfill(3))
            map_d_names.add(d["name"])
            for w in d.get("wards") or []:
                map_w_codes.add(str(w["code"]).zfill(5))
                map_w_names.add(w["name"])
                
    info(f"Mapping chứa: {len(map_p_codes)} tỉnh, {len(map_d_codes)} huyện, {len(map_w_codes)} xã/phường")

    def check_missing(items, map_codes, map_names, level_name):
        miss = []
        match_code = 0
        match_name = 0
        for item in items:
            if item["Code"] in map_codes:
                match_code += 1
            else:
                name = item.get("Name", "")
                full_name = item.get("FullName", "")
                matched = False
                if full_name in map_names or name in map_names:
                    matched = True
                else:
                    for mn in map_names:
                        if mn.endswith(" " + name):
                            matched = True
                            break
                            
                if matched:
                    match_name += 1
                else:
                    miss.append(item["Code"])
        
        total = len(items)
        if miss:
            err(f"Thiếu {len(miss)} {level_name} (Khớp Code: {match_code}, Khớp Tên: {match_name}): {sorted(miss)[:10]}...")
        else:
            ok(f"Đã đủ {total} {level_name} (Khớp Code: {match_code}, Khớp Tên: {match_name})")

    all_map_names = map_p_names | map_d_names | map_w_names

    if old:
        print("\n  [So sánh với OLD data]")
        check_missing(old["provinces"], map_p_codes, all_map_names, "tỉnh CŨ")
        check_missing(old["districts"], map_d_codes, all_map_names, "huyện CŨ")
        check_missing(old["wards"], map_w_codes, all_map_names, "xã/phường CŨ")

    if new:
        print("\n  [So sánh với NEW data]")
        check_missing(new["provinces"], map_p_codes, all_map_names, "tỉnh MỚI")
        check_missing(new["wards"], map_w_codes, all_map_names, "xã/phường MỚI")


# ============================================================
# SIMULATE COLLECTIONS
# ============================================================

def test_simulate_collections(old, new):
    hr("SIMULATE COLLECTIONS — Kết quả sau khi tách")

    if new:
        new_province_docs = [{k: v for k, v in p.items() if k != "Wards"} for p in new["provinces"]]
        new_ward_docs     = [{k: v for k, v in w.items() if not k.startswith("_")} for w in new["wards"]]
        print("\n  [NEW collections]")
        ok(f"provinces_new: {len(new_province_docs)} documents")
        ok(f"wards_new:     {len(new_ward_docs)} documents")
        print("\n  [Ward mẫu — NEW]")
        for k, v in new_ward_docs[0].items():
            print(f"    {k}: {v!r}")

    if old:
        old_province_docs = [{k: v for k, v in p.items() if k != "District"} for p in old["provinces"]]
        old_district_docs = [{k: v for k, v in d.items() if k not in ("Ward",) and not k.startswith("_")} for d in old["districts"]]
        old_ward_docs     = [{k: v for k, v in w.items() if not k.startswith("_")} for w in old["wards"]]
        print("\n  [OLD collections]")
        ok(f"provinces_old: {len(old_province_docs)} documents")
        ok(f"districts_old: {len(old_district_docs)} documents")
        ok(f"wards_old:     {len(old_ward_docs)} documents")
        print("\n  [Ward mẫu — OLD]")
        for k, v in old_ward_docs[0].items():
            print(f"    {k}: {v!r}")


# ============================================================
# MAIN
# ============================================================

def main():
    print("\n" + "🔍 " * 20)
    print("  KIỂM TRA CẤU TRÚC OLD DATA & NEW DATA")
    print("🔍 " * 20)

    new = test_new_data(NEW_DATA)
    old = test_old_data(OLD_DATA)
    test_compare(old, new)
    test_mapping(MAPPING_FILE, old, new)
    test_simulate_collections(old, new)

    hr("KẾT QUẢ TỔNG HỢP")
    print("""
  ✅ = OK, sẵn sàng
  ⚠️  = Cần xem xét thêm
  ❌  = Cần xử lý trước khi import

  Bước tiếp theo:
    1. Gửi province_mapping.json để xác minh
    2. Script build ward_mapping tự động (old Code → new Code)
    3. Import vào MongoDB
""")

if __name__ == "__main__":
    main()