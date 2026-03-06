import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
import os
import re
import time

# 환경변수 로드
load_dotenv()
DB_URL = os.getenv("DATABASE_URL")
engine = create_engine(DB_URL)

start_time = time.time()
print("CSV 파일 읽는 중...")

# 1️⃣ CSV 로드
df = pd.read_csv(
    "CCTV정보.csv",
    encoding="cp949",
    usecols=[
        "소재지도로명주소",
        "설치목적구분",
        "카메라대수",
        "WGS84위도",
        "WGS84경도"
    ],
    low_memory=False
)

# 2️⃣ 숫자 변환
df["WGS84위도"] = pd.to_numeric(df["WGS84위도"], errors="coerce")
df["WGS84경도"] = pd.to_numeric(df["WGS84경도"], errors="coerce")
df["카메라대수"] = pd.to_numeric(df["카메라대수"], errors="coerce")

# 3️⃣ 위경도 없는 행 제거
df = df.dropna(subset=["WGS84위도", "WGS84경도"])

# 4️⃣ 주소에서 동/구/시 추출
def extract_district(addr):
    if not isinstance(addr, str):
        return None  # 문자열 아니면 NaN 처리

    # 1) 특별시/광역시/특별자치도 (서울, 부산, …)
    match = re.search(r'^(서울|부산|대구|인천|광주|대전|울산|세종|제주)(특별시|광역시|특별자치도)\s(\S+구)', addr)
    if match:
        return f"{match.group(1)} {match.group(3)}"

    # 2) 도 + 시 (경기도 수원시, 강원도 춘천시 등)
    match2 = re.search(r'^(경기도|강원도|충청북도|충청남도|전라북도|전라남도|경상북도|경상남도|제주도)\s(\S+시)', addr)
    if match2:
        return f"{match2.group(1)} {match2.group(2)}"

    # 3) 추출 안되면 NaN 처리
    return None

# 적용 후 NaN 제거
df["district_name"] = df["소재지도로명주소"].apply(extract_district)
df = df.dropna(subset=["district_name"])

df["district_name"] = df["소재지도로명주소"].apply(extract_district)

# 5️⃣ dict 변환
records = df.to_dict(orient="records")

# 6️⃣ DB에 INSERT
print("DB에 저장 중...")
with engine.begin() as conn:
    conn.execute(text("""
        INSERT INTO cctv (
            district_name,
            purpose,
            camera_count,
            latitude,
            longitude,
            geom
        )
        VALUES (
            :district_name,
            :설치목적구분,
            :카메라대수,
            :WGS84위도,
            :WGS84경도,
            ST_SetSRID(ST_MakePoint(:WGS84경도, :WGS84위도), 4326)
        )
    """), records)

end_time = time.time()
print("✅ CCTV 데이터 적재 완료!")
print(f"총 {len(records)}건 저장")
print(f"소요 시간: {round(end_time - start_time, 2)}초")