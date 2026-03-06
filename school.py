# import pandas as pd
# from sqlalchemy import create_engine, text
#
# # DB 연결
# engine = create_engine(
#     "postgresql+psycopg2://myprouser:mypassword@localhost:5432/myprodb"
# )
#
# # CSV 읽기
# df = pd.read_csv("school_info.csv", encoding="cp949")
#
# with engine.begin() as conn:   # 자동 commit
#     for _, row in df.iterrows():
#         conn.execute(text("""
#             INSERT INTO schools (school_name, school_type, address)
#             VALUES (:name, :type, :address)
#             ON CONFLICT (school_name) DO NOTHING
#         """), {
#             "name": row["학교명"],
#             "type": row["학교종류명"],
#             "address": row["도로명주소"]
#         })
#
# print("schools 기본정보 insert 완료")

import requests
from sqlalchemy import create_engine, text
import os
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor, as_completed

load_dotenv()
KAKAO_API_KEY = os.getenv("KAKAO_API_KEY")

engine = create_engine(
    os.getenv("DATABASE_URL"),
    pool_size=10, # 병령 처리 커넥션 풀 관리
    max_overflow=20
)

def geocode(address):
    url = "https://dapi.kakao.com/v2/local/search/address.json"
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    params = {"query": address}

    try:
        res = requests.get(url, headers=headers, params=params, timeout=5)

        if res.status_code != 200:
            return None, None

        data = res.json()
        if data.get("documents"):
            doc = data["documents"][0]
            return float(doc["y"]), float(doc["x"])  # lat, lng

    except:
        pass

    return None, None

def process_row(row):
    lat, lng = geocode(row.address)
    if lat and lng:
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE schools
                SET lat = :lat,
                    lng = :lng,
                    geom = ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography
                WHERE id = :id
            """), {"lat": lat, "lng": lng, "id": row.id})
        return f"SUCCESS {row.id}"
    return f"SKIP {row.id}"

# 🔥 DB에서 업데이트할 행 가져오기
with engine.connect() as conn:
    result = conn.execute(text("""
        SELECT id, address
        FROM schools
        WHERE geom IS NULL
    """))
    rows = result.fetchall()

# 🔥 병렬 처리 (속도 3~5배 향상)
with ThreadPoolExecutor(max_workers=5) as executor: # 최대 5개 스레드 동시 실행
    futures = [executor.submit(process_row, row) for row in rows] # 각 학교를 별도 스레드에서 처리
    for future in as_completed(futures): # 완료되는 순서대로 결과 출력
        print(future.result())

print("빠른 지오코딩 완료")