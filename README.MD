### Seed Data
- 대출 정보 (오픈데이터에서 주거 관련 대출 정보) 가져오기

### cctv
- CCTV위치 경도 위도 저장 및 주소 변환 (EX. 서울시 종로구) DB화

### school_location
- 학교 위치를 DB화

### school
- DB에서 저장된 위치를 기반으로 학교의 위도 경도로 변화 후 DB에 같이 저장

### crim
- 범죄 발생 종류와 위치를 저장

### chnage_location
- DB에 저장되어 있는 매물을 주소를 기반으로 위도 경도 저장 후 DB에 같이 저장

### 실행 방법
- uvicorn main app --reload -- port 포트번호

