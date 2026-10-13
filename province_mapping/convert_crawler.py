import requests
import json
import time
import random
import logging
import os
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

INPUT_FILE = 'old_units_hierarchy.json'
OUTPUT_FILE = 'converted_mapping.json'
CHECKPOINT_FILE = 'convert_checkpoint.json'

def get_session():
    session = requests.Session()
    session.headers.update({
        'accept': '*/*',
        'accept-language': 'en-US,en;q=0.9',
        'authorization': 'Bearer 1a2215ef4689d7c5e24092a68847bfc45060ff0296243b77f7278ae65e7e1464',
        'host': 'api.tracuudiachi.io.vn',
        'origin': 'https://tracuudiachi.io.vn',
        'referer': 'https://tracuudiachi.io.vn/',
        'user-agent': 'Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36 CrKey/1.54.250320 Edg/147.0.0.0'
    })
    
    retries = Retry(total=5,
                    backoff_factor=1,
                    status_forcelist=[ 429, 500, 502, 503, 504 ])
    session.mount('http://', HTTPAdapter(max_retries=retries))
    session.mount('https://', HTTPAdapter(max_retries=retries))
    
    return session

def load_checkpoint():
    if os.path.exists(CHECKPOINT_FILE):
        try:
            with open(CHECKPOINT_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logging.error(f"Lỗi đọc checkpoint: {e}")
    return {'completed_wards': [], 'mapping_data': []}

def save_checkpoint(completed_wards, mapping_data):
    with open(CHECKPOINT_FILE, 'w', encoding='utf-8') as f:
        json.dump({
            'completed_wards': completed_wards,
            'mapping_data': mapping_data
        }, f, ensure_ascii=False, indent=2)
        
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(mapping_data, f, ensure_ascii=False, indent=2)

def convert_address(session, p_code, d_code, w_code):
    url = "https://api.tracuudiachi.io.vn/api/v1/convert-address"
    payload = {
        "province_code": p_code,
        "district_code": d_code,
        "ward_code": w_code
    }
    try:
        response = session.post(url, json=payload, timeout=20)
        response.raise_for_status()
        res_json = response.json()
        if res_json.get('status'):
            return res_json.get('data')
        else:
            logging.warning(f"API trả về status false cho {p_code}-{d_code}-{w_code}")
            return None
    except Exception as e:
        logging.error(f"Lỗi convert địa chỉ {p_code}-{d_code}-{w_code}: {e}")
        return None

def main():
    if not os.path.exists(INPUT_FILE):
        logging.error(f"Không tìm thấy file {INPUT_FILE}. Hãy chắc chắn bạn đã chạy xong script lấy danh sách.")
        return
        
    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        provinces = json.load(f)
        
    session = get_session()
    checkpoint = load_checkpoint()
    
    completed_wards = checkpoint.get('completed_wards', [])
    mapping_data = checkpoint.get('mapping_data', [])
    
    # Dùng set để check nhanh hơn
    completed_set = set(completed_wards)
    
    # Gom tất cả các xã vào một danh sách phẳng để dễ theo dõi tiến độ
    all_tasks = []
    for prov in provinces:
        for dist in prov.get('districts', []):
            for ward in dist.get('wards', []):
                all_tasks.append({
                    'p_code': prov.get('code'),
                    'd_code': dist.get('code'),
                    'w_code': ward.get('code'),
                    'p_name': prov.get('name'),
                    'd_name': dist.get('name'),
                    'w_name': ward.get('name')
                })
                
    total_tasks = len(all_tasks)
    logging.info(f"Tổng số xã cần convert: {total_tasks}")
    logging.info(f"Đã convert trước đó: {len(completed_set)}")
    
    count = 0
    save_interval = 20 # Lưu checkpoint mỗi 20 request thành công
    
    for task in all_tasks:
        p_code = task['p_code']
        d_code = task['d_code']
        w_code = task['w_code']
        
        ward_id = f"{p_code}_{d_code}_{w_code}"
        
        if ward_id in completed_set:
            continue
            
        logging.info(f"[{len(completed_set) + 1}/{total_tasks}] Convert: {task['p_name']} > {task['d_name']} > {task['w_name']}")
        
        result = convert_address(session, p_code, d_code, w_code)
        
        if result:
            mapping_data.append(result)
            completed_set.add(ward_id)
            completed_wards.append(ward_id)
            count += 1
            
            # Tự động lưu checkpoint theo chu kỳ để tránh mất data
            if count >= save_interval:
                save_checkpoint(completed_wards, mapping_data)
                logging.info(f"-> Đã lưu checkpoint tự động ({len(completed_set)}/{total_tasks})")
                count = 0
                
        # Delay ngẫu nhiên để không bị block IP vì gửi liên tục 10000 request
        time.sleep(random.uniform(0.3, 0.8))
        
    # Lưu lần cuối cùng
    save_checkpoint(completed_wards, mapping_data)
    logging.info("Hoàn tất toàn bộ tiến trình convert!")

if __name__ == "__main__":
    main()
