"""
app.py — FastAPI Province Mapping Service
==========================================
API chuyển đổi tỉnh/thành cũ (63) sang mới (34) + UI test.

Chạy:
    source ../venv/bin/activate
    uvicorn app:app --reload --port 8080

Hoặc:
    ../venv/bin/python app.py
"""

import json
import os
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# ============================================================
# CONFIG
# ============================================================
BASE_DIR = Path(__file__).parent
OLD_VN_UNIT   = BASE_DIR / "old_data" / "mongo_data_vn_unit.json"
NEW_VN_UNIT   = BASE_DIR / "new_data" / "mongo_data_vn_unit.json"
MAPPING_FILE  = BASE_DIR / "old_units_hierarchy.json"
OLD_REGIONS   = BASE_DIR / "old_data" / "administrative_regions.json"
NEW_REGIONS   = BASE_DIR / "new_data" / "administrative_regions.json"
OLD_ADM_UNITS = BASE_DIR / "old_data" / "administrative_units.json"
NEW_ADM_UNITS = BASE_DIR / "new_data" / "administrative_units.json"

# ============================================================
# LOAD DATA
# ============================================================
def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

print("📂 Loading data...")
old_data_raw = load_json(OLD_VN_UNIT)
new_data_raw = load_json(NEW_VN_UNIT)
mapping_data = load_json(MAPPING_FILE)
old_regions  = load_json(OLD_REGIONS)
new_regions  = load_json(NEW_REGIONS)
old_adm_units = load_json(OLD_ADM_UNITS)
new_adm_units = load_json(NEW_ADM_UNITS)

# --- Build indexes ---
old_provinces = {}
old_districts = {}
old_wards = {}

for p in old_data_raw:
    if p.get("Type") == "province":
        code = p["Code"]
        old_provinces[code] = {
            "code": code,
            "name": p["Name"],
            "fullName": p["FullName"],
            "nameEn": p.get("NameEn", ""),
            "codeName": p["CodeName"],
            "unitId": p["AdministrativeUnitId"],
            "regionId": p.get("AdministrativeRegionId"),
            "districtCount": len(p.get("District") or []),
            "wardCount": sum(len(d.get("Ward") or []) for d in (p.get("District") or [])),
        }
        for d in (p.get("District") or []):
            old_districts[d["Code"]] = {
                "code": d["Code"],
                "name": d["Name"],
                "fullName": d["FullName"],
                "provinceCode": d["ProvinceCode"],
                "provinceName": p["FullName"],
                "unitId": d["AdministrativeUnitId"],
            }
            for w in (d.get("Ward") or []):
                old_wards[w["Code"]] = {
                    "code": w["Code"],
                    "name": w["Name"],
                    "fullName": w["FullName"],
                    "districtCode": w.get("DistrictCode"),
                    "districtName": d["FullName"],
                    "provinceCode": p["Code"],
                    "provinceName": p["FullName"],
                    "unitId": w["AdministrativeUnitId"],
                }

new_provinces = {}
new_wards_map = {}

for p in new_data_raw:
    if p.get("Type") == "province":
        code = p["Code"]
        new_provinces[code] = {
            "code": code,
            "name": p["Name"],
            "fullName": p["FullName"],
            "nameEn": p.get("NameEn", ""),
            "codeName": p["CodeName"],
            "unitId": p["AdministrativeUnitId"],
            "wardCount": len(p.get("Wards") or []),
        }
        for w in (p.get("Wards") or []):
            new_wards_map[w["Code"]] = {
                "code": w["Code"],
                "name": w["Name"],
                "fullName": w["FullName"],
                "provinceCode": w.get("ProvinceCode"),
                "provinceName": p["FullName"],
                "unitId": w["AdministrativeUnitId"],
            }

# --- Load explicit mappings ---
PROV_MAPPING_FILE = BASE_DIR / "province_mapping.json"
WARD_MAPPING_FILE = BASE_DIR / "converted_mapping.json"

prov_mapping_raw = load_json(PROV_MAPPING_FILE)
ward_mapping_raw = load_json(WARD_MAPPING_FILE)

mapping_list = prov_mapping_raw.get("mapping", [])
old_to_new = {}
new_to_old = {}
type_counts = {"keep": 0, "merge": 0, "merge_rename": 0}

for m in mapping_list:
    new_code = m["new_code"]
    m_type = m["type"]
    type_counts[m_type] = type_counts.get(m_type, 0) + 1
    
    new_to_old[new_code] = {
        "new_code": new_code,
        "new_name": m["new_name"],
        "old_provinces": m["old_provinces"],
        "type": m_type
    }
    
    for op in m["old_provinces"]:
        old_to_new[op["old_code"]] = {
            "new_code": new_code,
            "new_name": m["new_name"],
            "old_code": op["old_code"],
            "old_name": op["old_name"],
            "type": m_type,
            "note": m.get("note", "")
        }

mapping_data_api = {
    "mapping": mapping_list,
    "types": type_counts
}

# Build Ward Mapping
ward_old_to_new = {}
ward_new_to_old = {}
ward_conversion_details = {}
for wm in ward_mapping_raw:
    old_code_str = str(wm["old_address"]["ward_code"]).zfill(5) # old_data has 5-digit strings
    ward_old_to_new[old_code_str] = wm
    for na in wm["new_addresses"]:
        if "ward_code" in na:
            new_code_str = str(na["ward_code"]).zfill(5)
            if new_code_str not in ward_new_to_old:
                ward_new_to_old[new_code_str] = []
            ward_new_to_old[new_code_str].append(wm["old_address"])
            if new_code_str not in ward_conversion_details:
                ward_conversion_details[new_code_str] = na

print(f"✅ Loaded: {len(old_provinces)} old provinces, {len(new_provinces)} new provinces")
print(f"✅ Loaded: {len(old_districts)} districts, {len(old_wards)} old wards, {len(new_wards_map)} new wards")
print(f"✅ Mapping: {len(old_to_new)} province entries from file, {len(ward_old_to_new)} ward entries from file, {len(ward_new_to_old)} reverse ward entries")


# ============================================================
# FASTAPI APP
# ============================================================
app = FastAPI(
    title="Province Mapping API",
    description="Chuyển đổi 63 tỉnh/thành cũ → 34 tỉnh/thành mới (Nghị quyết 2025)",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# MODELS
# ============================================================
class ConvertRequest(BaseModel):
    old_codes: list[str]


# ============================================================
# API ENDPOINTS
# ============================================================

@app.get("/api/old-provinces", tags=["Provinces"])
def get_old_provinces():
    """Danh sách 63 tỉnh/thành cũ"""
    return {
        "count": len(old_provinces),
        "provinces": sorted(old_provinces.values(), key=lambda x: x["code"]),
    }


@app.get("/api/new-provinces", tags=["Provinces"])
def get_new_provinces():
    """Danh sách 34 tỉnh/thành mới"""
    return {
        "count": len(new_provinces),
        "provinces": sorted(new_provinces.values(), key=lambda x: x["code"]),
    }


@app.get("/api/mapping", tags=["Mapping"])
def get_mapping():
    """Bảng mapping đầy đủ 63 → 34"""
    return mapping_data_api


@app.get("/api/convert/{old_code}", tags=["Mapping"])
def convert_province(old_code: str):
    """Chuyển đổi 1 tỉnh cũ → tỉnh mới"""
    if old_code not in old_to_new:
        raise HTTPException(404, f"Không tìm thấy tỉnh cũ với code '{old_code}'")

    result = old_to_new[old_code]
    new_info = new_provinces.get(result["new_code"], {})
    old_info = old_provinces.get(old_code, {})

    # Lấy các tỉnh cũ khác cùng nhập vào tỉnh mới này
    siblings = new_to_old.get(result["new_code"], {}).get("old_provinces", [])

    return {
        "old": old_info,
        "new": new_info,
        "mapping": result,
        "merged_with": [s for s in siblings if s["old_code"] != old_code],
    }


@app.post("/api/convert-batch", tags=["Mapping"])
def convert_batch(req: ConvertRequest):
    """Chuyển đổi nhiều tỉnh cũ cùng lúc"""
    results = []
    errors = []
    for code in req.old_codes:
        if code in old_to_new:
            results.append({
                "old_code": code,
                "old_name": old_to_new[code]["old_name"],
                "new_code": old_to_new[code]["new_code"],
                "new_name": old_to_new[code]["new_name"],
                "type": old_to_new[code]["type"],
            })
        else:
            errors.append({"code": code, "error": "Không tìm thấy"})
    return {"results": results, "errors": errors}


@app.get("/api/new-province/{new_code}", tags=["Provinces"])
def get_new_province_detail(new_code: str):
    """Chi tiết 1 tỉnh mới + các tỉnh cũ đã sáp nhập"""
    if new_code not in new_provinces:
        raise HTTPException(404, f"Không tìm thấy tỉnh mới với code '{new_code}'")

    entry = new_to_old.get(new_code, {})
    return {
        "province": new_provinces[new_code],
        "mapping": entry,
        "wards": sorted(
            [w for w in new_wards_map.values() if w["provinceCode"] == new_code],
            key=lambda x: x["code"]
        ),
    }


@app.get("/api/old-province/{old_code}", tags=["Provinces"])
def get_old_province_detail(old_code: str):
    """Chi tiết 1 tỉnh cũ + các quận/huyện + chuyển đổi sang tỉnh mới nào"""
    if old_code not in old_provinces:
        raise HTTPException(404, f"Không tìm thấy tỉnh cũ với code '{old_code}'")

    districts = sorted(
        [d for d in old_districts.values() if d["provinceCode"] == old_code],
        key=lambda x: x["code"]
    )

    mapping = old_to_new.get(old_code)

    return {
        "province": old_provinces[old_code],
        "districts": districts,
        "mapping": mapping,
    }


@app.get("/api/search", tags=["Search"])
def search_provinces(
    q: str = Query(..., min_length=1, description="Từ khóa tìm kiếm"),
    dataset: str = Query("both", description="old, new, hoặc both"),
):
    """Tìm kiếm tỉnh/thành theo tên"""
    q_lower = q.lower()
    results = []

    if dataset in ("old", "both"):
        for p in old_provinces.values():
            if (q_lower in p["name"].lower()
                or q_lower in p["fullName"].lower()
                or q_lower in p.get("nameEn", "").lower()
                or q_lower in p["code"]):
                mapping = old_to_new.get(p["code"])
                results.append({
                    "dataset": "old",
                    "code": p["code"],
                    "name": p["name"],
                    "fullName": p["fullName"],
                    "mapping": mapping,
                })

    if dataset in ("new", "both"):
        for p in new_provinces.values():
            if (q_lower in p["name"].lower()
                or q_lower in p["fullName"].lower()
                or q_lower in p.get("nameEn", "").lower()
                or q_lower in p["code"]):
                old_list = new_to_old.get(p["code"], {}).get("old_provinces", [])
                results.append({
                    "dataset": "new",
                    "code": p["code"],
                    "name": p["name"],
                    "fullName": p["fullName"],
                    "old_provinces": old_list,
                })

    return {"query": q, "count": len(results), "results": results}


@app.get("/api/search-ward", tags=["Wards"])
def search_ward(
    q: str = Query(..., min_length=2, description="Tên xã/phường cần tìm"),
    province_code: Optional[str] = Query(None, description="Lọc theo code tỉnh cũ"),
):
    """Tìm kiếm xã/phường (và huyện) cũ theo tên (có thể lọc theo tỉnh)"""
    q_lower = q.lower()
    results = []
    
    # Hỗ trợ tìm kiếm cả huyện (cho các Đặc khu như Bạch Long Vĩ)
    for d in old_districts.values():
        if province_code and d.get("provinceCode") != province_code:
            continue
        if q_lower in d["name"].lower() or q_lower in d["fullName"].lower() or q_lower in d["code"]:
            d_mock = d.copy()
            d_mock["districtName"] = d["fullName"]
            d_mock["dataset"] = "old"
            results.append(d_mock)
            
    for w in old_wards.values():
        if province_code and w.get("provinceCode") != province_code:
            continue
        if q_lower in w["name"].lower() or q_lower in w["fullName"].lower() or q_lower in w["code"]:
            w_mock = w.copy()
            w_mock["dataset"] = "old"
            results.append(w_mock)
        if len(results) >= 50:
            break
            
    if len(results) < 50:
        for nw in new_wards_map.values():
            if province_code and nw.get("provinceCode") != province_code:
                continue
            if q_lower in nw["name"].lower() or q_lower in nw["fullName"].lower() or q_lower in nw["code"]:
                w_mock = nw.copy()
                w_mock["dataset"] = "new"
                results.append(w_mock)
            if len(results) >= 50:
                break
                
    return {"query": q, "count": len(results), "results": results}


@app.get("/api/convert-ward/{old_ward_code}", tags=["Wards"])
def convert_ward(old_ward_code: str):
    """Chuyển đổi 1 xã/phường cũ → xã/phường mới (nếu có) + tỉnh mới"""
    if old_ward_code in old_wards:
        old_w = old_wards[old_ward_code]
    elif old_ward_code in old_districts:
        old_w = old_districts[old_ward_code]
        old_w["districtName"] = old_w["fullName"] # mock for UI
    else:
        raise HTTPException(404, f"Không tìm thấy xã/phường/huyện cũ với code '{old_ward_code}'")

    old_p_code = old_w["provinceCode"]

    # Province mapping
    prov_mapping = old_to_new.get(old_p_code)
    new_prov = new_provinces.get(prov_mapping["new_code"]) if prov_mapping else None

    # explicit ward mapping from converted_mapping.json
    new_w = None
    status = "merged"
    suggestion = None
    
    if old_ward_code in ward_old_to_new:
        w_map = ward_old_to_new[old_ward_code]
        if w_map["new_addresses"] and "ward_code" in w_map["new_addresses"][0]:
            target_code = str(w_map["new_addresses"][0]["ward_code"]).zfill(5)
            new_w = new_wards_map.get(target_code)
            if new_w:
                status = "mapped_by_file"
    
    # Fallback to name/code if explicit mapping missing
    if not new_w and new_prov:
        new_w = new_wards_map.get(old_ward_code)
        if new_w:
            status = "same_code"
        else:
            old_name = old_w.get("name", "")
            old_full_name = old_w.get("fullName", "")
            for nw in new_wards_map.values():
                if nw["provinceCode"] == new_prov["code"]:
                    if nw["fullName"] == old_full_name or nw["name"] == old_name or nw["fullName"].endswith(" " + old_name):
                        new_w = nw
                        status = "same_name"
                        break
            
            if not new_w:
                new_prov_code = new_prov["code"]
                province_wards = sorted(
                    [w for w in new_wards_map.values() if w["provinceCode"] == new_prov_code],
                    key=lambda x: x["code"]
                )
                old_code_int = int(old_ward_code)
                closest = None
                min_diff = float('inf')
                for pw in province_wards:
                    diff = abs(int(pw["code"]) - old_code_int)
                    if diff < min_diff:
                        min_diff = diff
                        closest = pw
                suggestion = closest

    return {
        "old_ward": old_w,
        "new_ward": new_w,
        "ward_status": status,
        "suggestion": suggestion,
        "old_province": old_provinces.get(old_p_code),
        "new_province": new_prov,
        "province_mapping": prov_mapping,
        "conversion_detail": ward_conversion_details.get(new_w["code"]) if new_w else None
    }


@app.get("/api/stats", tags=["Stats"])
def get_stats():
    """Thống kê tổng quan"""
    type_counts = {}
    for entry in mapping_data_api["mapping"]:
        t = entry["type"]
        type_counts[t] = type_counts.get(t, 0) + 1

    return {
        "old": {
            "provinces": len(old_provinces),
            "districts": len(old_districts),
            "wards": len(old_wards),
        },
        "new": {
            "provinces": len(new_provinces),
            "wards": len(new_wards_map),
        },
        "mapping": {
            "total_entries": len(mapping_list),
            "types": type_counts,
        },
        "regions": len(old_regions),
    }


# ============================================================
# UI — Serve inline HTML
# ============================================================
@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def serve_ui():
    html_path = BASE_DIR / "ui.html"
    return html_path.read_text(encoding="utf-8")


# ============================================================
# RUN
# ============================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8080, reload=True)

@app.get("/api/districts", tags=["Data"])
def get_districts(province_code: str = Query(...)):
    """Lấy danh sách quận/huyện cũ theo tỉnh"""
    districts = [d for d in old_districts.values() if d["provinceCode"] == province_code]
    return {"districts": sorted(districts, key=lambda x: x["name"])}

@app.get("/api/wards", tags=["Data"])
def get_wards(district_code: str = Query(...)):
    """Lấy danh sách xã/phường cũ theo huyện"""
    wards = [w for w in old_wards.values() if w["districtCode"] == district_code]
    return {"wards": sorted(wards, key=lambda x: x["name"])}

@app.get("/api/new-wards", tags=["Data"])
def get_new_wards(province_code: str = Query(...)):
    """Lấy danh sách xã/phường mới theo tỉnh"""
    wards = [w for w in new_wards_map.values() if w["provinceCode"] == province_code]
    return {"wards": sorted(wards, key=lambda x: x["name"])}

@app.get("/api/convert-new-ward/{new_ward_code}", tags=["Wards"])
def convert_new_ward(new_ward_code: str):
    """Chuyển đổi 1 xã/phường mới → các xã/phường/huyện cũ (Reverse Mapping)"""
    if new_ward_code not in new_wards_map:
        raise HTTPException(404, f"Không tìm thấy xã/phường mới với code '{new_ward_code}'")
        
    new_w = new_wards_map[new_ward_code]
    new_prov = new_provinces.get(new_w["provinceCode"])
    
    mapped_old_units = []
    
    # Check explicit reverse mapping from converted_mapping.json
    if new_ward_code in ward_new_to_old:
        for old_addr in ward_new_to_old[new_ward_code]:
            old_w_code_str = str(old_addr["ward_code"]).zfill(5)
            if old_w_code_str in old_wards:
                mapped_old_units.append(old_wards[old_w_code_str])
            elif old_w_code_str in old_districts:
                d = old_districts[old_w_code_str].copy()
                d["districtName"] = d["fullName"]
                mapped_old_units.append(d)
                
    if not mapped_old_units:
        # 1. Match by code
        if new_ward_code in old_wards:
            mapped_old_units.append(old_wards[new_ward_code])
        elif new_ward_code in old_districts:
            d = old_districts[new_ward_code].copy()
            d["districtName"] = d["fullName"]
            mapped_old_units.append(d)
            
        # 2. Match by name
        for old_w_code, old_w in old_wards.items():
            if old_w_code == new_ward_code:
                continue
            old_p_code = old_w["provinceCode"]
            prov_mapping = old_to_new.get(old_p_code)
            if not prov_mapping or prov_mapping["new_code"] != new_w["provinceCode"]:
                continue
            if old_w_code not in new_wards_map:
                old_name = old_w.get("name", "")
                old_full_name = old_w.get("fullName", "")
                if new_w["fullName"] == old_full_name or new_w["name"] == old_name or new_w["fullName"].endswith(" " + old_name):
                    mapped_old_units.append(old_w)
                
        for old_d_code, old_d in old_districts.items():
            if old_d_code == new_ward_code:
                continue
            old_p_code = old_d["provinceCode"]
            prov_mapping = old_to_new.get(old_p_code)
            if not prov_mapping or prov_mapping["new_code"] != new_w["provinceCode"]:
                continue
            if old_d_code not in new_wards_map:
                old_name = old_d.get("name", "")
                old_full_name = old_d.get("fullName", "")
                if new_w["fullName"] == old_full_name or new_w["name"] == old_name or new_w["fullName"].endswith(" " + old_name):
                    d = old_d.copy()
                    d["districtName"] = d["fullName"]
                    mapped_old_units.append(d)
                    
    return {
        "new_ward": new_w,
        "new_province": new_prov,
        "old_units": mapped_old_units,
        "conversion_detail": ward_conversion_details.get(new_ward_code)
    }
