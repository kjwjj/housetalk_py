import os

import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

engine = create_engine(os.getenv("DATABASE_URL"))

def load_crime_csv():
    df = pd.read_csv(
        "crime.csv",
        encoding="cp949"
    )

    # 범죄 컬럼 제외한 나머지 전부 지역 컬럼
    district_cols = [
        col for col in df.columns
        if col not in ["범죄대분류", "범죄중분류"]
    ]

    records = []

    for _, row in df.iterrows():
        for col in district_cols:
            crime_value = row[col]

            # NaN 방지
            if pd.isna(crime_value):
                continue

            records.append({
                "district_name": col.strip(),  # 예: 서울 종로구
                "crime_major": row["범죄대분류"],
                "crime_minor": row["범죄중분류"],
                "crime_count": int(crime_value)
            })

    with engine.begin() as conn:
        for r in records:
            conn.execute(text("""
                INSERT INTO district_crime_raw
                (district_name, crime_major, crime_minor, crime_count)
                VALUES (:district_name, :crime_major, :crime_minor, :crime_count)
            """), r)

    print(f"총 {len(records)}건 범죄 데이터 적재 완료")


if __name__ == "__main__":
    load_crime_csv()