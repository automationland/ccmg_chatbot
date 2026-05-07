import requests
import json
import time
import random
import logging
import os

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

OUTPUT_FILE = 'old_units_hierarchy.json'
CHECKPOINT_FILE = 'hierarchy_checkpoint.json'

def get_session():
    session = requests.Session()
    session.headers.update({
        'accept': '*/*',
        'accept-language': 'en-US,en;q=0.9',
        'authorization': 'Bearer 1a2215ef4689d7c5e24092a68847bfc45060ff0296243b77f7278ae65e7e1464',
        'host': 'api.tracuudiachi.io.vn',
        'origin': 'https://tracuudiachi.io.vn',
        'referer': 'https://tracuudiachi.io.vn/',
        'user-agent': 'Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36'
    })
    return session

def load_checkpoint():
    if os.path.exists(CHECKPOINT_FILE):
        try:
            with open(CHECKPOINT_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            pass
    return {'completed_provinces': [], 'data': []}

def save_checkpoint(completed_provinces, data):
    with open(CHECKPOINT_FILE, 'w', encoding='utf-8') as f:
        json.dump({'completed_provinces': completed_provinces, 'data': data}, f, ensure_ascii=False, indent=2)
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def fetch_provinces(session):
    url = "https://api.tracuudiachi.io.vn/api/v1/provinces?icpp=1000"
    try:
        r = session.get(url, timeout=30)
        r.raise_for_status()
        return r.json().get('data', [])
    except Exception as e:
        logging.error(f"Lỗi lấy Tỉnh/Thành phố: {e}")
        return []

def fetch_districts(session, province_code):
    url = f"https://api.tracuudiachi.io.vn/api/v1/provinces/{province_code}/districts"
    try:
        r = session.get(url, timeout=30)
        r.raise_for_status()
        data = r.json()
        if isinstance(data, dict) and 'data' in data:
            return data['data']
        # Xử lý trường hợp data trả về object có keys là số
        if isinstance(data, dict):
            return [v for k, v in data.items() if isinstance(v, dict) and 'code' in v]
        if isinstance(data, list):
            return data
        return []
    except Exception as e:
        logging.error(f"Lỗi lấy Quận/Huyện cho tỉnh {province_code}: {e}")
        return []

def fetch_wards(session, province_code, district_code):
    # Dùng đúng đường dẫn chuẩn lấy phường/xã của từng huyện
    url = f"https://api.tracuudiachi.io.vn/api/v1/provinces/{province_code}/districts/{district_code}/wards"
    try:
        r = session.get(url, timeout=30)
        r.raise_for_status()
        data = r.json()
        if isinstance(data, dict) and 'data' in data:
            return data['data']
        if isinstance(data, dict):
            return [v for k, v in data.items() if isinstance(v, dict) and 'code' in v]
        if isinstance(data, list):
            return data
        return []
    except Exception as e:
        logging.error(f"Lỗi lấy Phường/Xã cho tỉnh {province_code}, huyện {district_code}: {e}")
        return []

def main():
    session = get_session()
    checkpoint = load_checkpoint()
    completed_provinces = checkpoint.get('completed_provinces', [])
    all_data = checkpoint.get('data', [])
    
    logging.info("Bắt đầu lấy danh sách 63 Tỉnh/Thành phố...")
    provinces = fetch_provinces(session)
    if not provinces:
        return
        
    for prov in provinces:
        p_code = prov.get('code')
        p_str = str(p_code)
        
        # Bỏ qua nếu đã lưu tỉnh này rồi
        if p_str in completed_provinces:
            logging.info(f"Bỏ qua tỉnh {prov.get('name')} (Đã cào)")
            continue
            
        logging.info(f"Đang xử lý Tỉnh: {prov.get('name')} (mã {p_code})")
        
        # Clone thông tin tỉnh
        prov_obj = {**prov, "districts": []}
        
        # Lấy danh sách huyện
        districts = fetch_districts(session, p_code)
        time.sleep(random.uniform(0.5, 1.0)) # Delay nhẹ
        
        for dist in districts:
            d_code = dist.get('code')
            logging.info(f"  + Lấy danh sách phường/xã cho huyện: {dist.get('name')} (mã {d_code})")
            
            # Lấy danh sách xã cho đúng huyện này
            wards = fetch_wards(session, p_code, d_code)
            
            # Gộp vào object huyện
            dist_obj = {**dist, "wards": wards}
            prov_obj["districts"].append(dist_obj)
            
            time.sleep(random.uniform(0.2, 0.5)) # Delay giữa các huyện
            
        # Thêm tỉnh đã hoàn tất vào mảng lớn và save checkpoint
        all_data.append(prov_obj)
        completed_provinces.append(p_str)
        save_checkpoint(completed_provinces, all_data)
        logging.info(f"-> Đã lưu thành công Tỉnh {prov.get('name')} gồm {len(districts)} Quận/Huyện.")

    logging.info(f"Hoàn tất cào danh sách 3 cấp! Dữ liệu xuất ra file '{OUTPUT_FILE}'.")

if __name__ == "__main__":
    main()
