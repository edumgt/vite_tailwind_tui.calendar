from fastapi import APIRouter, Depends

from .. import db
from ..security import require_auth
from .watchlist import fetch_latest_earnings

router = APIRouter(prefix="/api/bigtech", tags=["bigtech"])

# MANGOS: 미국 대형 IT/빅테크 및 AI 관련 기업. 상장사는 실적 컨센서스를 크롤링해 표시하고,
# 비상장 기업(Anthropic·OpenAI·SpaceX)은 티커/실적 데이터가 없어 "비상장" 배지만 표시한다.
MANGOS = [
    {"ticker": "MSFT", "asset_name": "Microsoft Corp.", "market": "US", "is_public": True},
    {"ticker": "AAPL", "asset_name": "Apple Inc.", "market": "US", "is_public": True},
    {"ticker": "NVDA", "asset_name": "NVIDIA Corp.", "market": "US", "is_public": True},
    {"ticker": "GOOGL", "asset_name": "Alphabet Inc.", "market": "US", "is_public": True},
    {"ticker": "META", "asset_name": "Meta Platforms Inc.", "market": "US", "is_public": True},
    {"ticker": "AMZN", "asset_name": "Amazon.com Inc.", "market": "US", "is_public": True},
    {"ticker": None, "asset_name": "Anthropic", "market": "PRIVATE", "is_public": False},
    {"ticker": None, "asset_name": "OpenAI", "market": "PRIVATE", "is_public": False},
    {"ticker": None, "asset_name": "SpaceX", "market": "PRIVATE", "is_public": False},
]

# 매출 컨센서스 YoY 성장률 기준 규칙 기반 전망 등급.
# 실제 투자 결정을 대신하는 예측이 아니라, 크롤링된 컨센서스 데이터를 요약해 보여주는 참고 지표다.
GROWTH_HIGH = 0.15
GROWTH_LOW = 0.0


PRIVATE_OUTLOOK = {
    "label": "비상장",
    "level": "private",
    "description": "비상장 기업으로 공개된 실적 컨센서스/발표일 데이터가 없습니다.",
}


def _classify_outlook(growth_yoy: float | None) -> dict:
    if growth_yoy is None:
        return {
            "label": "데이터 없음",
            "level": "unknown",
            "description": "실적 컨센서스 데이터가 아직 수집되지 않았습니다.",
        }
    if growth_yoy >= GROWTH_HIGH:
        return {
            "label": "AI 투자 확대 가능성 높음",
            "level": "high",
            "description": f"매출 컨센서스가 전년 동기 대비 {growth_yoy:.1%} 증가할 것으로 예상되어, 추가 AI 인프라 투자 여력이 있는 것으로 참고됩니다.",
        }
    if growth_yoy >= GROWTH_LOW:
        return {
            "label": "중립 (안정적 성장)",
            "level": "medium",
            "description": f"매출 컨센서스가 전년 동기 대비 {growth_yoy:.1%} 수준으로, 완만한 성장세가 참고됩니다.",
        }
    return {
        "label": "성장 둔화 · 보수적 전환 가능성",
        "level": "low",
        "description": f"매출 컨센서스가 전년 동기 대비 {growth_yoy:.1%}로 둔화되어, 투자 속도 조절 가능성이 참고됩니다.",
    }


@router.get("/mangos")
def get_mangos_outlook(payload: dict = Depends(require_auth)):
    """MANGOS(대형 빅테크·AI 기업)의 실적 일정과 매출 컨센서스 기반 규칙형 전망 지표를 반환한다.

    주의: 'AI 관련 투자 전망'은 크롤링된 실적 컨센서스(매출 YoY 성장률)를 기준으로 한
    규칙 기반 참고 지표이며, 실제 기업의 AI 투자 계획을 예측하는 지표가 아니다.
    비상장 기업(Anthropic·OpenAI·SpaceX)은 티커가 없어 실적 데이터를 조회하지 않는다.
    """
    with db.get_cursor() as cur:
        results = []
        for company in MANGOS:
            if not company["is_public"]:
                results.append({**company, "earnings": None, "outlook": PRIVATE_OUTLOOK})
                continue

            earnings = fetch_latest_earnings(cur, company["ticker"])
            growth = earnings["revenue_growth_yoy"] if earnings else None
            results.append({
                **company,
                "earnings": earnings,
                "outlook": _classify_outlook(growth),
            })

    return results
