import os
import requests
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
from time import sleep

# -------------------------------
# 환경설정
# -------------------------------
load_dotenv()

NEIS_KEY = os.getenv("NEIS_API_KEY")
KAKAO_API_KEY = os.getenv("KAKAO_API_KEY")
DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_engine(DATABASE_URL)

# -------------------------------
# schools 테이블 생성 (없으면)
# -------------------------------
with engine.connect() as conn:
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS schools (
            id SERIAL PRIMARY KEY,
            school_name TEXT UNIQUE,
            school_type TEXT,
            address TEXT,
            lat DOUBLE PRECISION,
            lng DOUBLE PRECISION
        )
    """))

# -------------------------------
# 카카오 지오코딩 함수
# -------------------------------
def geocode(address):
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    url = "https://dapi.kakao.com/v2/local/search/address.json"
    try:
        res = requests.get(url, headers=headers, params={"query": address})
        res.raise_for_status()
        data = res.json()
    except Exception as e:
        print(f"Geocode API error: {e}")
        return None, None

    if data.get("documents"):
        doc = data["documents"][0]
        return float(doc["y"]), float(doc["x"])
    return None, None

# -------------------------------
# NEIS 학교 기본정보 API 호출
# -------------------------------
def fetch_schools(pIndex=1, pSize=1000):
    url = "https://open.neis.go.kr/hub/schoolInfo"
    params = {
        "KEY": NEIS_KEY,
        "Type": "json",
        "pIndex": pIndex,
        "pSize": pSize
    }
    try:
        res = requests.get(url, params=params)
        res.raise_for_status()
        data = res.json()
    except Exception as e:
        print(f"NEIS API error: {e}")
        return []

    if "schoolInfo" in data:
        return data["schoolInfo"][0]["row"]
    return []

# -------------------------------
# DB 저장
# -------------------------------
def save_school(school):
    name = school.get("SCHUL_NM")
    school_type = school.get("SCHUL_KND_SC_NM")
    address = school.get("ORG_RDNMA")

    if not name or not address:
        return

    lat, lng = geocode(address)
    if lat is None:
        print(f"주소 좌표 변환 실패: {address}")
        return

    sql = text("""
        INSERT INTO schools (school_name, school_type, address, lat, lng)
        VALUES (:name, :type, :address, :lat, :lng)
        ON CONFLICT (school_name) DO NOTHING
    """)

    with engine.connect() as conn:
        conn.execute(sql, {
            "name": name,
            "type": school_type,
            "address": address,
            "lat": lat,
            "lng": lng
        })
    print(f"저장 완료: {name} ({school_type})")

# -------------------------------
# 전체 수집 실행
# -------------------------------
def main():
    pIndex = 1
    while True:
        schools = fetch_schools(pIndex=pIndex)
        if not schools:
            break
        for s in schools:
            save_school(s)
            sleep(0.1)  # 카카오 API 호출 제한 대응
        print(f"{pIndex} 페이지 완료")
        pIndex += 1

if __name__ == "__main__":
    main()