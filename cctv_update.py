import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
import os
import re

load_dotenv()
engine = create_engine(os.getenv("DATABASE_URL"))

# 1️⃣ cctv 테이블 전체 불러오기
cctv_df = pd.read_sql("SELECT id, district_name FROM cctv", engine)

# 2️⃣ 주소에서 동/구 추출
def extract_district(addr):
    match = re.search(r'([가-힣]+(특별시|광역시|도)\s\S+구)', addr)
    return match.group(1) if match else None

cctv_df['district_name_simple'] = cctv_df['district_name'].apply(extract_district)

# 3️⃣ DB에 반영 (UPDATE)
with engine.begin() as conn:
    for idx, row in cctv_df.iterrows():
        conn.execute(
            text("UPDATE cctv SET district_name = :district_name_simple WHERE id = :id"),
            {"district_name_simple": row['district_name_simple'], "id": row['id']}
        )

print("✅ CCTV 동/구 컬럼 업데이트 완료!")