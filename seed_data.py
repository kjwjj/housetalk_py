import requests
import xmltodict
import unidecode
import re

from dotenv import load_dotenv
from openai import OpenAI
from pinecone import Pinecone, ServerlessSpec
import os

load_dotenv()
OPENAI_API_KEY=os.getenv('OPENAI_API_KEY')
PINECONE_API_KEY=os.getenv('PINECONE_API_KEY')
SERVICE_KEY=os.getenv('SERVICE_KEY')
client = OpenAI(api_key=OPENAI_API_KEY)
pc = Pinecone(api_key=PINECONE_API_KEY)
INDEX_NAME = os.getenv("INDEX_NAME")

try:
    existing_indexes = pc.list_indexes()
except Exception as e:
    print("Pinecone 인덱스 조회 실패:", e)
    existing_indexes = []

if INDEX_NAME in existing_indexes:
    print(f"인덱스 '{INDEX_NAME}' 이미 존재, 생성 생략")
else:
    try:
        pc.create_index(
            name=INDEX_NAME,
            dimension=1536,
            metric="cosine",
            spec=ServerlessSpec(cloud="aws", region="us-east-1")
        )
        print(f"인덱스 '{INDEX_NAME}' 새로 생성 완료")
    except Exception as e:
        print("⚠인덱스 생성 중 오류 발생:", e)

index = pc.Index(INDEX_NAME)

def make_ascii_id(text: str) -> str:
    ascii_text = unidecode.unidecode(text)
    ascii_text = re.sub(r'[^A-Za-z0-9_]', '_', ascii_text)
    return ascii_text[:256]

all_items = []
page = 1
num_per_page = 1000

while True:
    params = {
        "serviceKey": SERVICE_KEY,
        "pageNo": page,
        "numOfRows": num_per_page,

        "_type": "xml"
    }

    res = requests.get(os.getenv('SERVICE_URL'), params=params)

    if not res.text.strip().startswith("<"):
        raise ValueError(f"API 응답이 XML이 아닙니다:\n{res.text[:500]}")

    json_data = xmltodict.parse(res.text)

    items_container = json_data.get("response", {}).get("body", {}).get("items")
    if not items_container:
        break

    items = items_container.get("item")
    if not items:
        break

    if isinstance(items, list):
        all_items.extend(items)
    else:
        all_items.append(items)

    print(f"{page}페이지 수집 완료, 누적 {len(all_items)}개")
    page += 1

print(f"🎉 총 {len(all_items)}개의 대출 상품 데이터 수집 완료")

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

    if len(vectors_to_upsert) >= batch_size:
        index.upsert(vectors_to_upsert)
        print(f"Batch 업서트 완료: {len(vectors_to_upsert)} vectors")
        vectors_to_upsert = []

if vectors_to_upsert:
    index.upsert(vectors_to_upsert)
    print(f"마지막 Batch 업서트 완료: {len(vectors_to_upsert)} vectors")

print("모든 대출 데이터 Vector DB 삽입 완료")
stats = index.describe_index_stats()
print("Current record count:", stats['total_vector_count'])