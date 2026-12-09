# 문서 수집 실패: 대상 파일 없음·허용 범위 밖 경로
class DocumentFetchError(Exception):
    pass


# 문서 읽기 오류: PDF를 열 수 없을 때 발생 (실패 단계 식별용)
class DocumentReadError(Exception):
    pass


# CLI 호출 오류: 실행 파일 없음·시간 초과·비정상 종료 (kind로 분류)
class AgentCallError(Exception):
    def __init__(self, kind: str, message: str = ""):
        super().__init__(f"{kind}: {message}" if message else kind)
        self.kind = kind


# 응답 형식 오류: JSON이 없거나 허용되지 않은 값
class AgentResponseError(Exception):
    pass
