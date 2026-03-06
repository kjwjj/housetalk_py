from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from datetime import date
import requests
import os
from dotenv import load_dotenv

# LangChain 관련
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool
from langchain.agents import AgentExecutor, create_openai_tools_agent
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain.memory import ConversationBufferMemory

# OpenAI + Pinecone
from openai import OpenAI
from pinecone import Pinecone

# -------------------------------
# 환경 변수 & 설정
# -------------------------------
load_dotenv()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 혹은 ["http://localhost:5173"]
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# DB
engine = create_engine(os.getenv("DATABASE_URL"))

# Kakao
KAKAO_API_KEY = os.getenv("KAKAO_API_KEY")

# OpenAI & Pinecone
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
INDEX_NAME = os.getenv("INDEX_NAME")

client = OpenAI(api_key=OPENAI_API_KEY)
pc = Pinecone(api_key=PINECONE_API_KEY)
index = pc.Index(INDEX_NAME)

# -------------------------------
# 요청 모델
# -------------------------------
class RecommendRequest(BaseModel):
    question: str

class LoanQuery(BaseModel):
    question: str
    loanAmount: float
    loanPeriod: float
    income: float

# -------------------------------
# Kakao 지오코딩
# -------------------------------
def geocode(query):
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    for url in ["https://dapi.kakao.com/v2/local/search/address.json",
                "https://dapi.kakao.com/v2/local/search/keyword.json"]:
        res = requests.get(url, headers=headers, params={"query": query})
        data = res.json()
        if data.get("documents"):
            doc = data["documents"][0]
            return float(doc["y"]), float(doc["x"])
    return None, None

# -------------------------------
# LangChain LLM + Memory
# -------------------------------
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
memory = ConversationBufferMemory(memory_key="chat_history", return_messages=True)

# -------------------------------
# 1️⃣ 부동산 Tool 정의 (search_house, analyze_school, analyze_amenities, analyze_crime)
# -------------------------------
@tool
def search_house(location: str, distance_m: int = 500, trade_type: str | None = None,
                 price_max: int | None = None, deposit_max: int | None = None,
                 rent_max: int | None = None, rooms_min: int | None = None,
                 maintenance_max: int | None = None, immediate: bool = False,
                 school_good: bool = False) -> str:
    """
    주변 매물을 검색한다.
    location을 기준으로 distance_m 반경 내 매물을 조회한다.
    학군 좋은 조건이 있으면 학교 3개 이상인 매물만 필터링한다.
    """
    if not location:
        return "검색할 위치를 입력해주세요."
    lat, lng = geocode(location)
    if not lat:
        return "위치를 찾을 수 없습니다."
    # --- SQL 쿼리 (이전 코드 그대로) ---
    query_sql = """
        SELECT h.name, h.address, h.rooms, h.type,
               l.trade_type, l.deposit, l.rent, l.sale_price, l.maintenance_fee, l.available_from,
               (SELECT COUNT(*) FROM schools s WHERE ST_DWithin(s.geom, h.location, :distance)) AS school_count
        FROM house h
        JOIN listings l ON h.id = l.house_id
        WHERE ST_DWithin(h.location, ST_SetSRID(ST_MakePoint(:lng, :lat),4326)::geography, :distance)
    """
    params = {"lng": lng, "lat": lat, "distance": distance_m}
    if trade_type:
        query_sql += " AND l.trade_type = :trade_type"
        params["trade_type"] = trade_type
    # --- 나머지 필터 및 fetch 그대로 ---
    with engine.connect() as conn:
        rows = conn.execute(text(query_sql), params).fetchall()
    if not rows:
        return "조건에 맞는 매물이 없습니다."
    response = f"📍 {distance_m}m 이내 추천 매물\n\n"
    for r in rows:
        response += f"🏠 {r.name} ({r.type}, 방 {r.rooms}개)\n📍 {r.address}\n🎓 주변 학교 수: {r.school_count}개\n"
        if r.trade_type == "MONTHLY":
            response += f"💰 보증금 {r.deposit}만원 / 월세 {r.rent}만원\n"
        elif r.trade_type == "JEONSE":
            response += f"💰 전세 {r.deposit}만원\n"
        elif r.trade_type == "SALE":
            response += f"💰 매매 {r.sale_price}만원\n"
        response += f"🧾 관리비 {r.maintenance_fee}만원\n🚪 입주일 {r.available_from}\n" + "-"*30 + "\n"
    return response

@tool
def analyze_school(location: str, distance_m: int = 1000) -> str:
    """
    특정 위치 주변의 학군을 분석한다.
    distance_m 반경 내 학교 개수와 유형별 개수를 반환한다.
    """
    if not location:
        return "검색할 위치를 입력해주세요."
    lat, lng = geocode(location)
    if not lat:
        return "위치를 찾을 수 없습니다."
    # --- SQL 쿼리 그대로 ---
    query_sql = """
        SELECT school_type, COUNT(*) as count
        FROM schools
        WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:lng, :lat),4326)::geography, :distance)
        GROUP BY school_type
    """
    params = {"lng": lng, "lat": lat, "distance": distance_m}
    with engine.connect() as conn:
        rows = conn.execute(text(query_sql), params).fetchall()
    if not rows:
        return "주변에 학교가 거의 없습니다."
    total = sum(r.count for r in rows)
    response = f"📍 {distance_m}m 내 학군 분석\n총 학교 수: {total}개\n"
    for r in rows:
        response += f"{r.school_type}: {r.count}개\n"
    if total >= 6:
        response += "\n🎓 학군이 매우 좋은 편입니다."
    elif total >= 3:
        response += "\n🎓 학군이 괜찮은 편입니다."
    else:
        response += "\n🎓 학군이 보통 수준입니다."
    return response

@tool
def analyze_amenities(location: str, distance_m: int = 500, types: list[str] | None = None) -> str:
    """
       특정 위치 주변 편의시설을 조회한다.
       types: ['마트', '카페', '병원', '편의점', '지하철역'] 등
       """
    if not location:
        return "검색할 위치를 입력해주세요."
    if types is None:
        types = ['마트','카페','병원','편의점','지하철역']
    lat, lng = geocode(location)
    if not lat:
        return "위치를 찾을 수 없습니다."
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    response_text = f"📍 {location} {distance_m}m 내 편의시설\n"
    for t in types:
        url = "https://dapi.kakao.com/v2/local/search/keyword.json"
        params = {"query": t, "x": lng, "y": lat, "radius": distance_m, "size": 5}
        res = requests.get(url, headers=headers, params=params)
        data = res.json()
        if data.get("documents"):
            response_text += f"🛒 {t}:\n"
            for doc in data["documents"]:
                name = doc["place_name"]
                address = doc["road_address_name"] or doc["address_name"]
                response_text += f" - {name} ({address})\n"
        else:
            response_text += f"🛒 {t}: 없음\n"
    return response_text

@tool
def analyze_crime(location: str, distance_m: int = 500) -> str:
    """
     특정 지역 치안 정보를 조회한다.
        - location 예: "서대문구", "서울 서대문구", "연가초등학교"
        - distance_m: CCTV 탐색 반경 (기본 500m)
        - 반환 정보:
            1) 범죄 발생 현황 (district_crime_raw 기준, 행정구 단위)
            2) CCTV 설치 현황 (cctv 테이블 기준, location 중심 distance_m 반경)
     """
    if not location:
        return "검색할 위치를 입력해주세요."
    lat, lng = geocode(location)
    if not lat:
        return "위치를 찾을 수 없습니다."
    # --- SQL 쿼리 그대로 ---
    query_crime = "SELECT crime_major, crime_minor, crime_count FROM district_crime_raw WHERE district_name = :district"
    params_crime = {"district": location.strip()}
    with engine.connect() as conn:
        crime_rows = conn.execute(text(query_crime), params_crime).fetchall()
    query_cctv = """
        SELECT purpose, SUM(camera_count) as total_cameras
        FROM cctv
        WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:lng, :lat),4326)::geography, :distance)
        GROUP BY purpose
    """
    params_cctv = {"lng": lng, "lat": lat, "distance": distance_m}
    with engine.connect() as conn:
        cctv_rows = conn.execute(text(query_cctv), params_cctv).fetchall()
    response = f"📍 {location} 치안 정보\n"
    if crime_rows:
        response += "🔹 범죄 발생\n"
        total_crimes = 0
        for r in crime_rows:
            response += f"{r.crime_major} - {r.crime_minor}: {r.crime_count}건\n"
            total_crimes += r.crime_count
        if total_crimes == 0:
            response += "\n✅ 범죄가 거의 없는 안전한 지역입니다."
        elif total_crimes < 5:
            response += "\n⚠️ 범죄 발생이 적은 편입니다."
        elif total_crimes < 10:
            response += "\n⚠️ 범죄 발생이 보통 수준입니다."
        else:
            response += "\n⚠️ 주의! 범죄 발생이 상대적으로 많은 지역입니다."
    else:
        response += "⚠️ 범죄 데이터는 시군구 단위에서만 조회 가능합니다.\n"
    if cctv_rows:
        response += "\n🔹 CCTV 설치 현황\n"
        for r in cctv_rows:
            response += f"{r.purpose}: {r.total_cameras}대\n"
    else:
        response += "\nCCTV 정보 없음"
    return response

# -------------------------------
# Agent Prompt 생성
# -------------------------------
prompt = ChatPromptTemplate.from_messages([
    ("system", """
너는 부동산 AI이다.
규칙:
- 매물 추천 질문 → search_house 호출
- 학군 분석 질문 → analyze_school 호출
- 편의시설 질문 → analyze_amenities 호출
- 치안 질문 → analyze_crime 호출
- 월세 → MONTHLY
- 전세 → JEONSE
- 매매 → SALE
- location은 반드시 포함
- 1분 = 80m
"""),
    MessagesPlaceholder(variable_name="chat_history"),
    ("human", "{input}"),
    MessagesPlaceholder(variable_name="agent_scratchpad"),
])

agent = create_openai_tools_agent(
    llm=llm,
    tools=[search_house, analyze_school, analyze_amenities, analyze_crime],
    prompt=prompt
)
agent_executor = AgentExecutor(agent=agent, tools=[search_house, analyze_school, analyze_amenities, analyze_crime],
                               memory=memory, verbose=True)

# -------------------------------
# 2️⃣ 부동산 추천 API
# -------------------------------
@app.post("/recommend")
def recommend(request: RecommendRequest):
    result = agent_executor.invoke({"input": request.question})
    return {"answer": result["output"]}

# -------------------------------
# 3️⃣ 대출 추천 API
# -------------------------------
def embed_text(text: str):
    response = client.embeddings.create(model="text-embedding-3-small", input=text)
    return response.data[0].embedding

def generate_answer(context: str, question: str):
    prompt = f"아래 대출 상품 정보를 참고해서 사용자 질문에 맞춰 추천 상품을 자연스럽게 답변해 주세요.\n{context}\n질문: {question}"
    completion = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "당신은 친절한 금융 상담 챗봇입니다."},
            {"role": "user", "content": prompt}
        ],
        temperature=0.7,
        max_tokens=1500
    )
    return completion.choices[0].message.content

# -------------------------------
# 대출 추천 API
# -------------------------------
@app.post("/query")
def query_loans(data: LoanQuery):
    user_text = f"금액: {data.loanAmount}, 기간: {data.loanPeriod}, 소득: {data.income}"
    user_embedding = embed_text(user_text)
    res = index.query(vector=user_embedding, top_k=5, include_metadata=True)
    matches = res.get("matches", [])
    if not matches:
        return {"answer": "조건에 맞는 대출 상품을 찾지 못했습니다."}

    context = ""
    for match in matches:
        meta = match.get("metadata", {})
        context += f"은행: {meta.get('ofrinstnm')}, 상품명: {meta.get('finprdnm')}, 최대금액: {meta.get('lnlmt')}만원, 최대기간: {meta.get('maxtotlntrm')}, 금리: {meta.get('irt')}\n"

    answer = generate_answer(context, data.question)
    return {"answer": answer}
