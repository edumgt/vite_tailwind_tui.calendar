from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import db
from ..security import require_auth

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


class WatchlistBody(BaseModel):
    ticker: str | None = None
    asset_name: str | None = None
    market: str = "KR"
    notes: str | None = None


class EarningsUpsertBody(BaseModel):
    ticker: str
    market: str
    asset_name: str | None = None
    fiscal_period: str
    report_date: str | None = None
    is_date_estimated: bool = True
    eps_estimate: float | None = None
    revenue_estimate: float | None = None
    revenue_growth_yoy: float | None = None
    currency: str = "KRW"
    source: str = "naver"


def _earnings_dict(r: dict) -> dict | None:
    if r.get("fiscal_period") is None:
        return None
    return {
        "fiscal_period": r["fiscal_period"],
        "report_date": r["report_date"].isoformat() if r["report_date"] else None,
        "is_date_estimated": r["is_date_estimated"],
        "eps_estimate": float(r["eps_estimate"]) if r["eps_estimate"] is not None else None,
        "revenue_estimate": float(r["revenue_estimate"]) if r["revenue_estimate"] is not None else None,
        "revenue_growth_yoy": float(r["revenue_growth_yoy"]) if r.get("revenue_growth_yoy") is not None else None,
        "currency": r["estimate_currency"],
        "source": r["source"],
        "updated_at": r["estimate_updated_at"].isoformat() if r["estimate_updated_at"] else None,
    }


_LATEST_EARNINGS_SELECT = """
    SELECT e.fiscal_period, e.report_date, e.is_date_estimated,
           e.eps_estimate, e.revenue_estimate, e.revenue_growth_yoy,
           e.currency AS estimate_currency, e.source, e.updated_at AS estimate_updated_at
    FROM earnings_estimates e
    WHERE e.ticker = %s
    ORDER BY e.report_date DESC NULLS LAST, e.updated_at DESC
    LIMIT 1;
"""


def fetch_latest_earnings(cur, ticker: str) -> dict | None:
    """주어진 티커의 가장 최근 실적 예상치를 조회한다 (다른 라우터에서도 재사용)."""
    cur.execute(_LATEST_EARNINGS_SELECT, (ticker,))
    row = cur.fetchone()
    return _earnings_dict(row) if row else None


@router.get("")
def list_watchlist(payload: dict = Depends(require_auth)):
    try:
        with db.get_cursor() as cur:
            cur.execute(
                """
                SELECT w.id, w.ticker, w.asset_name, w.market, w.notes,
                       e.fiscal_period, e.report_date, e.is_date_estimated,
                       e.eps_estimate, e.revenue_estimate, e.revenue_growth_yoy,
                       e.currency AS estimate_currency,
                       e.source, e.updated_at AS estimate_updated_at
                FROM watchlist_items w
                LEFT JOIN LATERAL (
                    SELECT * FROM earnings_estimates ee
                    WHERE ee.ticker = w.ticker
                    ORDER BY ee.report_date DESC NULLS LAST, ee.updated_at DESC
                    LIMIT 1
                ) e ON TRUE
                WHERE w.user_id = %s
                ORDER BY w.created_at;
                """,
                (payload["sub"],),
            )
            rows = cur.fetchall()
    except Exception:
        raise HTTPException(status_code=500, detail="관심 종목 조회 실패")

    return [
        {
            "id": r["id"],
            "ticker": r["ticker"],
            "asset_name": r["asset_name"],
            "market": r["market"],
            "notes": r["notes"],
            "earnings": _earnings_dict(r),
        }
        for r in rows
    ]


@router.get("/tickers")
def list_all_tickers(payload: dict = Depends(require_auth)):
    """모든 사용자의 관심 종목을 종목 단위로 중복 제거해 반환한다.

    실적 크롤러(Airflow)가 어떤 종목을 크롤링해야 하는지 알아내기 위해 사용한다.
    사용자 식별 정보는 포함하지 않는다.
    """
    try:
        with db.get_cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT ticker, market, asset_name
                FROM watchlist_items
                ORDER BY ticker;
                """,
            )
            rows = cur.fetchall()
    except Exception:
        raise HTTPException(status_code=500, detail="종목 목록 조회 실패")

    return [
        {"ticker": r["ticker"], "market": r["market"], "asset_name": r["asset_name"]}
        for r in rows
    ]


@router.post("", status_code=201)
def add_watchlist_item(body: WatchlistBody, payload: dict = Depends(require_auth)):
    if not body.ticker or not body.asset_name:
        raise HTTPException(status_code=400, detail="ticker, asset_name은 필수입니다.")

    try:
        with db.get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO watchlist_items (user_id, ticker, asset_name, market, notes)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (user_id, ticker) DO UPDATE
                  SET asset_name = EXCLUDED.asset_name,
                      market = EXCLUDED.market,
                      notes = EXCLUDED.notes
                RETURNING id;
                """,
                (payload["sub"], body.ticker, body.asset_name, body.market, body.notes or ""),
            )
            row = cur.fetchone()
    except Exception:
        raise HTTPException(status_code=500, detail="관심 종목 추가 실패")

    return {"id": row["id"]}


@router.delete("/{item_id}")
def delete_watchlist_item(item_id: int, payload: dict = Depends(require_auth)):
    try:
        with db.get_cursor(commit=True) as cur:
            cur.execute(
                "DELETE FROM watchlist_items WHERE id = %s AND user_id = %s;",
                (item_id, payload["sub"]),
            )
    except Exception:
        raise HTTPException(status_code=500, detail="삭제 실패")

    return {"message": "삭제 완료"}


@router.post("/earnings", status_code=201)
def upsert_earnings_estimate(body: EarningsUpsertBody, payload: dict = Depends(require_auth)):
    """크롤러가 수집한 실적 예상치/발표일을 저장한다 (종목 단위 공용 데이터)."""
    try:
        with db.get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO earnings_estimates
                  (ticker, market, asset_name, fiscal_period, report_date, is_date_estimated,
                   eps_estimate, revenue_estimate, revenue_growth_yoy, currency, source, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (ticker, fiscal_period) DO UPDATE
                  SET report_date = EXCLUDED.report_date,
                      is_date_estimated = EXCLUDED.is_date_estimated,
                      eps_estimate = EXCLUDED.eps_estimate,
                      revenue_estimate = EXCLUDED.revenue_estimate,
                      revenue_growth_yoy = EXCLUDED.revenue_growth_yoy,
                      currency = EXCLUDED.currency,
                      source = EXCLUDED.source,
                      updated_at = NOW()
                RETURNING id;
                """,
                (body.ticker, body.market, body.asset_name, body.fiscal_period, body.report_date,
                 body.is_date_estimated, body.eps_estimate, body.revenue_estimate, body.revenue_growth_yoy,
                 body.currency, body.source),
            )
            row = cur.fetchone()
    except Exception:
        raise HTTPException(status_code=500, detail="실적 예상치 저장 실패")

    return {"id": row["id"]}
