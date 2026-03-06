import requests
from sqlalchemy import create_engine, text
import os
from dotenv import load_dotenv

load_dotenv()
KAKAO_API_KEY = os.getenv("KAKAO_API_KEY")

engine = create_engine(
    os.getenv("DATABASE_URL")
)

def geocode(address):
    url = "https://dapi.kakao.com/v2/local/search/address.json"
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    params = {"query": address}

    res = requests.get(url, headers=headers, params=params)

    print("STATUS:", res.status_code)
    print("RESPONSE:", res.text)

    data = res.json()

    if "documents" in data and data["documents"]:
        doc = data["documents"][0]
        return float(doc["y"]), float(doc["x"])
    return None, None


with engine.connect() as conn:
    result = conn.execute(text("SELECT id, address FROM house"))

    for row in result:
        lat, lng = geocode(row.address)

        if lat:
            conn.execute(text("""
                UPDATE house
                SET location = ST_MakePoint(:lng, :lat)::geography
                WHERE id = :id
            """), {"lng": lng, "lat": lat, "id": row.id})

    conn.commit()

print("위치 업데이트 완료")