# 추천 1 | 상품 정보·API 요청·질의 변환·추천 결과의 데이터 형식 정의
# 담당 범위: 데이터 형식·입력 조건 정의 / 검색·API 호출·DB 저장 제외
# BaseModel: 데이터 파싱·검증 / Field: 기본값·범위·설명 지정
# Structured Output: 출력 형식 검증 / 추천 내용의 사실성 별도 검증 필요
from pydantic import BaseModel, Field, model_validator

# 1. 상품 식별 정보 및 가격·카테고리 필터용 메타데이터
class KoreanProductMetadata(BaseModel):
    """PGVector JSONB 컬럼에 저장할 korean_products.json 표준 메타데이터 스키마"""
    product_id: str = Field(description="상품 고유 SKU (예: SKU-0193-16ZD90SP)")
    model_code: str = Field(description="제조사 세부 모델코드 (예: 16ZD90SP-KR0193)")
    title: str = Field(description="한국어 상품명 전체")
    brand: str = Field(description="브랜드명 (예: LG전자, ASUS, Apple, DELL)")
    category: str = Field(description="카테고리 (예: 노트북, 모니터, 키보드, 마우스, 오디오, 태블릿, 외장SSD, 도킹스테이션)")
    price: int = Field(ge=0, description="판매 가격 (원)")

# 2. 상품 적재 API 요청 본문: 파일 경로·배치 크기
class CatalogSyncRequest(BaseModel):
    file_path: str = Field(default="data/korean_products.json", description="적재할 상품 JSON 파일 경로")
    batch_size: int = Field(default=100, ge=10, le=500, description="임베딩 API 배치 처리 단위")

# 3. 고객 활동 로그: 최근 검색·클릭 상품명·관심 카테고리·예산
class UserActivityLog(BaseModel):
    """고객의 최근 쇼핑 활동 로그"""
    recent_searches: list[str] = Field(
        default=["16ZD90SP-KR0193", "RTX4070 가벼운 노트북", "64GB 램 랩탑"],
        description="최근 검색 키워드 목록",
    )
    clicked_products: list[str] = Field(
        default=[
            "LG전자 그램 프로 16 [16ZD90SP-KR0193]",
            "ASUS ROG 제피러스 G16 [GU605MV-KR0057]",
        ],
        description="최근 클릭하여 상세페이지를 조회한 상품명 목록",
    )
    preferred_category: str | None = Field(default="노트북", description="관심 카테고리 필터 (선택)")
    max_budget: int | None = Field(default=1800000, ge=0, description="고객 선호 최대 예산 (원)")

# 4. 하이브리드 검색 요청: 검색어·검색 가중치·RRF 상수·결과 개수
class HybridSearchRequest(BaseModel):
    query: str = Field(default="16ZD90SP-KR0193 코어 울트라7 64GB 노트북", description="검색 질의")
    category: str | None = Field(default="노트북", description="카테고리 필터 (선택)")
    bm25_weight: float = Field(default=0.6, ge=0.0, le=1.0, description="BM25 가중치")
    vector_weight: float = Field(default=0.4, ge=0.0, le=1.0, description="Vector 가중치")
    rrf_k: int = Field(default=60, ge=1, le=100, description="RRF 완충 상수 k")
    top_k: int = Field(default=5, ge=1, le=10)

    # 검색 가중치 합계 검증
    @model_validator(mode="after")
    def validate_weights(self):
        if self.bm25_weight + self.vector_weight <= 0:
            raise ValueError("검색 가중치 합계는 0보다 커야 합니다.")
        return self

# 5. 개인화 추천 요청: 현재 자연어 요청·활동 로그·추천 개수
class PersonalizedRecommendRequest(BaseModel):
    user_request: str = Field(
        default="외부 미팅과 출장이 잦은데 백팩에 넣고 다니면서 도커 컨테이너 여러 개랑 로컬 LLM 돌릴 노트북 추천해줘",
        description="고객의 현재 자연어 요청",
    )
    activity_log: UserActivityLog = Field(default_factory=UserActivityLog)
    top_k: int = Field(default=3, ge=1, le=5)

# 6. LLM 질의 변환 결과: 키워드 질의·의미 질의·구매 의도 요약
class RewrittenQueryOutput(BaseModel):
    """LLM 모델 이원화 Query 변환 스키마"""
    keyword_query: str = Field(description="BM25 검색에 최적화된 모델코드/브랜드/스펙 중심 공백 구분 키워드")
    semantic_query: str = Field(description="PGVector 검색에 최적화된 사용 목적/리뷰 감성 중심 서술형 질의")
    intent_summary: str = Field(description="활동 로그와 현재 요청을 통합한 핵심 구매 의도 1줄 요약")

# 7. 개별 추천 항목: 후보 번호·적합도·스펙 요약·추천 이유
class RerankedItem(BaseModel):
    doc_index: int = Field(ge=1, description="후보 상품 번호 (1부터 시작)")
    relevance_score: float = Field(ge=0.0, le=1.0, description="고객 구매 의도와의 적합도 점수 (0.0 ~ 1.0)")
    compressed_spec: str = Field(description="원본 스펙과 설명에서 추출한 핵심 요약 (1문장)")
    recommend_reason: str = Field(description="고객 활동 로그 및 리뷰와 연결된 맞춤형 추천 사유")

# 8. 리랭킹 출력: 적합도 순으로 정렬한 최종 추천 항목 목록
class RerankOutput(BaseModel):
    """LLM 모델 Re-ranking 및 맥락 압축 출력 스키마"""
    selected_items: list[RerankedItem] = Field(description="적합도 순으로 재정렬된 최종 추천 상품 목록")
