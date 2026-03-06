import requests
import xmltodict
import unidecode
import re

from dotenv import load_dotenv
from openai import OpenAI
from pinecone import Pinecone, ServerlessSpec
import os

load_dotenv()
# -----------------------------
# 환경 변수
# -----------------------------
OPENAI_API_KEY=os.getenv('OPENAI_API_KEY')
PINECONE_API_KEY=os.getenv('PINECONE_API_KEY')
SERVICE_KEY=os.getenv('SERVICE_KEY')

# -----------------------------
# 1️⃣ OpenAI / Pinecone 클라이언트
# -----------------------------
client = OpenAI(api_key=OPENAI_API_KEY)
pc = Pinecone(api_key=PINECONE_API_KEY)
INDEX_NAME = os.getenv("INDEX_NAME")

# -----------------------------
# 2️⃣ Pinecone 인덱스 생성/재사용
# -----------------------------
try:
    existing_indexes = pc.list_indexes()
except Exception as e:
    print("❌ Pinecone 인덱스 조회 실패:", e)
    existing_indexes = []

if INDEX_NAME in existing_indexes:
    print(f"✅ 인덱스 '{INDEX_NAME}' 이미 존재, 생성 생략")
else:
    try:
        pc.create_index(
            name=INDEX_NAME,
            dimension=1536,
            metric="cosine",
            spec=ServerlessSpec(cloud="aws", region="us-east-1")
        )
        print(f"✅ 인덱스 '{INDEX_NAME}' 새로 생성 완료")
    except Exception as e:
        print("⚠️ 인덱스 생성 중 오류 발생:", e)

index = pc.Index(INDEX_NAME)

# -----------------------------
# 3️⃣ ASCII-safe Vector ID 생성 함수
# -----------------------------
def make_ascii_id(text: str) -> str:
    ascii_text = unidecode.unidecode(text)          # 한글 → 영어 발음
    ascii_text = re.sub(r'[^A-Za-z0-9_]', '_', ascii_text)  # 특수문자 제거
    return ascii_text[:256]  # Pinecone 최대 ID 길이 제한

# -----------------------------
# 4️⃣ 공공 대출 API 호출
# -----------------------------
all_items = []
page = 1
num_per_page = 1000  # 한 페이지당 30개

while True:
    params = {
        "serviceKey": SERVICE_KEY,
        "pageNo": page,
        "numOfRows": num_per_page,

        "_type": "xml"
    }

    res = requests.get(os.getenv('SERVICE_URL'), params=params)

    if not res.text.strip().startswith("<"):
        raise ValueError(f"❌ API 응답이 XML이 아닙니다:\n{res.text[:500]}")

    json_data = xmltodict.parse(res.text)

    # items 안전하게 가져오기
    items_container = json_data.get("response", {}).get("body", {}).get("items")
    if not items_container:
        break  # 더 이상 데이터 없으면 종료

    items = items_container.get("item")
    if not items:
        break  # 아이템이 없으면 종료

    # 리스트/단일 객체 처리
    if isinstance(items, list):
        all_items.extend(items)
    else:
        all_items.append(items)

    print(f"✅ {page}페이지 수집 완료, 누적 {len(all_items)}개")
    page += 1

print(f"🎉 총 {len(all_items)}개의 대출 상품 데이터 수집 완료")

# -----------------------------
# 5️⃣ Vector DB batch 업서트
# -----------------------------
batch_size = 50  # 한 번에 50개씩 업서트
vectors_to_upsert = []

for item in all_items:
    text = (
        f"은행: {item.get('ofrinstnm')}, "
        f"상품명: {item.get('finprdnm')}, "
        f"최대금액: {item.get('lnlmt')}, "
        f"최대기간: {item.get('maxtotlntrm')}, "
        f"금리: {item.get('irt')}"
    )

    embedding_response = client.embeddings.create(
        model="text-embedding-3-small",
        input=text
    )
    embedding = embedding_response.data[0].embedding

    metadata = {
        "ofrinstnm": item.get("ofrinstnm"),
        "finprdnm": item.get("finprdnm"),
        "lnlmt": item.get("lnlmt"),
        "maxtotlntrm": item.get("maxtotlntrm"),
        "irt": item.get("irt")
    }

    vector_id = make_ascii_id(f"{item.get('finprdnm')}_{item.get('ofrinstnm')}_{len(vectors_to_upsert)}")

    vectors_to_upsert.append({
        "id": vector_id,
        "values": embedding,
        "metadata": metadata
    })

    # batch 단위 업서트
    if len(vectors_to_upsert) >= batch_size:
        index.upsert(vectors_to_upsert)
        print(f"✅ Batch 업서트 완료: {len(vectors_to_upsert)} vectors")
        vectors_to_upsert = []

# 남은 벡터 업서트
if vectors_to_upsert:
    index.upsert(vectors_to_upsert)
    print(f"✅ 마지막 Batch 업서트 완료: {len(vectors_to_upsert)} vectors")

# 최종 기록 확인
print("✅ 모든 대출 데이터 Vector DB 삽입 완료")
stats = index.describe_index_stats()
print("Current record count:", stats['total_vector_count'])