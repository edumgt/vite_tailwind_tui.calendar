"""
earnings_crawler_dag.py
========================
사용자들이 등록한 관심 종목(워치리스트)의 실적 예상치(EPS·매출 컨센서스)와
실적 발표(예정)일을 크롤링하여 InvestFlow 백엔드에 반영합니다.

- 국내(KR) 종목: 네이버 모바일 증권 JSON API(m.stock.naver.com)에서
  컨센서스 EPS/PER와 차기 예상 분기(매출액/영업이익/순이익)를 가져옵니다.
  네이버 API는 정확한 발표 예정일을 제공하지 않으므로, 자본시장법상
  분기보고서 제출 기한(분기말 + 45일)을 기준으로 발표 예정일을 추정합니다
  (is_date_estimated=True로 저장).
- 미국(US) 종목: Yahoo Finance 비공개 JSON API(query2.finance.yahoo.com)의
  calendarEvents/earningsTrend 모듈에서 실제 발표(예정)일과
  EPS/매출 컨센서스를 가져옵니다.

수집한 데이터는:
  1) POST /api/watchlist/earnings 로 실적 예상치 테이블에 upsert
  2) POST /api/calendar/events 로 사용자 캘린더에 'earnings' 이벤트 생성
     (중복 방지: 제목에 [EARN-{ticker}-{fiscal_period}] 태그 포함)
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone

import requests
from airflow import DAG
from airflow.operators.python import PythonOperator

log = logging.getLogger(__name__)

BACKEND_URL = os.environ.get("BACKEND_URL", "http://192.168.253.1:8301")
BACKEND_USER = os.environ.get("BACKEND_USER", "test1")
BACKEND_PASS = os.environ.get("BACKEND_PASS", "123456")

KST = timezone(timedelta(hours=9))

UA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
}

# 국내 상장사 분기보고서 제출 기한(자본시장법 시행령 제73조): 분기말로부터 45일 이내
KR_REPORT_LAG_DAYS = 45


# ── 백엔드 연동 헬퍼 ─────────────────────────────────────────────────────────

def _backend_login() -> str:
    resp = requests.post(
        f"{BACKEND_URL}/api/auth/login",
        json={"username": BACKEND_USER, "password": BACKEND_PASS},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["token"]


def _fetch_watchlist_tickers(token: str) -> list[dict]:
    resp = requests.get(
        f"{BACKEND_URL}/api/watchlist/tickers",
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


# ── 국내(KR) 크롤링: 네이버 모바일 증권 API ──────────────────────────────────

def _crawl_kr_earnings(ticker: str) -> dict | None:
    """네이버 모바일 증권 API에서 컨센서스 EPS/PER, 차기 예상 분기 실적을 가져온다."""
    integ = requests.get(
        f"https://m.stock.naver.com/api/stock/{ticker}/integration",
        headers=UA_HEADERS, timeout=15,
    )
    integ.raise_for_status()
    integ_data = integ.json()

    cns_eps = None
    for info in integ_data.get("totalInfos") or []:
        if info.get("code") == "cnsEps":
            m = re.search(r"-?[\d,]+", info.get("value", ""))
            if m:
                cns_eps = float(m.group().replace(",", ""))
            break

    quarter = requests.get(
        f"https://m.stock.naver.com/api/stock/{ticker}/finance/quarter",
        headers=UA_HEADERS, timeout=15,
    )
    quarter.raise_for_status()
    quarter_data = quarter.json().get("financeInfo") or {}

    tr_titles = quarter_data.get("trTitleList") or []
    consensus_title = next((t for t in tr_titles if t.get("isConsensus") == "Y"), None)
    if not consensus_title:
        # 컨센서스(차기 예상) 분기가 없으면 실적 발표 예정 데이터 없음
        return None

    period_key = consensus_title["key"]          # 예: "202606"
    fiscal_period = consensus_title["title"].rstrip(".")  # 예: "2026.06"

    prior_year_key = str(int(period_key) - 100)  # 예: "202606" → "202506" (전년 동기)

    revenue_estimate = None
    revenue_prior_year = None
    for row in quarter_data.get("rowList") or []:
        if row.get("title") == "매출액":
            columns = row.get("columns") or {}
            revenue_estimate = _parse_naver_amount(columns.get(period_key))
            revenue_prior_year = _parse_naver_amount(columns.get(prior_year_key))
            break

    revenue_growth_yoy = None
    if revenue_estimate is not None and revenue_prior_year:
        revenue_growth_yoy = (revenue_estimate - revenue_prior_year) / revenue_prior_year

    quarter_end = _parse_kr_period_end(fiscal_period)
    report_date = quarter_end + timedelta(days=KR_REPORT_LAG_DAYS) if quarter_end else None

    return {
        "ticker": ticker,
        "market": "KR",
        "fiscal_period": fiscal_period,
        "report_date": report_date.isoformat() if report_date else None,
        "is_date_estimated": True,
        "eps_estimate": cns_eps,
        "revenue_estimate": revenue_estimate,
        "revenue_growth_yoy": revenue_growth_yoy,
        "currency": "KRW",
        "source": "naver",
    }


def _parse_naver_amount(cell: dict | None) -> float | None:
    """네이버 재무 API의 억원 단위 문자열 셀 → 원 단위 float"""
    raw = (cell or {}).get("value")
    if not raw:
        return None
    m = re.search(r"-?[\d,]+", raw)
    if not m:
        return None
    return float(m.group().replace(",", "")) * 100_000_000  # 억원 → 원


def _parse_kr_period_end(fiscal_period: str) -> datetime | None:
    """'2026.06' (연.월) → 해당 월 마지막 날짜"""
    m = re.match(r"(\d{4})\.(\d{1,2})", fiscal_period)
    if not m:
        return None
    year, month = int(m.group(1)), int(m.group(2))
    next_month = datetime(year + (month // 12), (month % 12) + 1, 1)
    return next_month - timedelta(days=1)


# ── 미국(US) 크롤링: Yahoo Finance API ───────────────────────────────────────

def _yahoo_crumb_session() -> tuple[requests.Session, str]:
    session = requests.Session()
    session.headers.update(UA_HEADERS)
    # 쿠키 발급 (crumb 발급 전제 조건)
    session.get("https://fc.yahoo.com", timeout=10)
    crumb_resp = session.get("https://query2.finance.yahoo.com/v1/test/getcrumb", timeout=10)
    crumb_resp.raise_for_status()
    return session, crumb_resp.text.strip()


def _crawl_us_earnings(session: requests.Session, crumb: str, ticker: str) -> dict | None:
    resp = session.get(
        f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{ticker}",
        params={"modules": "calendarEvents,earningsTrend", "crumb": crumb},
        timeout=15,
    )
    resp.raise_for_status()
    results = resp.json().get("quoteSummary", {}).get("result") or []
    if not results:
        return None

    calendar_events = (results[0].get("calendarEvents") or {}).get("earnings") or {}
    earnings_dates = calendar_events.get("earningsDate") or []
    if not earnings_dates:
        return None

    report_date = earnings_dates[0].get("fmt")
    is_estimated = bool(calendar_events.get("isEarningsDateEstimate", True))
    eps_estimate = (calendar_events.get("earningsAverage") or {}).get("raw")
    revenue_estimate = (calendar_events.get("revenueAverage") or {}).get("raw")

    trend = (results[0].get("earningsTrend") or {}).get("trend") or []
    current_quarter = next((t for t in trend if t.get("period") == "0q"), None)
    fiscal_period = (current_quarter or {}).get("endDate") or report_date
    revenue_growth_yoy = ((current_quarter or {}).get("revenueEstimate") or {}).get("growth", {}).get("raw")

    return {
        "ticker": ticker,
        "market": "US",
        "fiscal_period": fiscal_period,
        "report_date": report_date,
        "is_date_estimated": is_estimated,
        "eps_estimate": eps_estimate,
        "revenue_estimate": revenue_estimate,
        "revenue_growth_yoy": revenue_growth_yoy,
        "currency": "USD",
        "source": "yahoo",
    }


# ── Task 함수 ────────────────────────────────────────────────────────────────

def crawl_and_sync_earnings(**context) -> None:
    token = _backend_login()
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    tickers = _fetch_watchlist_tickers(token)
    if not tickers:
        log.info("관심 종목이 없어 크롤링을 건너뜁니다.")
        return

    kr_tickers = [t for t in tickers if t["market"] == "KR"]
    us_tickers = [t for t in tickers if t["market"] == "US"]
    log.info("관심 종목 %d개 (KR %d / US %d) 크롤링 시작", len(tickers), len(kr_tickers), len(us_tickers))

    estimates: list[dict] = []

    for t in kr_tickers:
        try:
            est = _crawl_kr_earnings(t["ticker"])
            if est:
                est["asset_name"] = t["asset_name"]
                estimates.append(est)
                log.info("KR 크롤링 성공: %s (%s)", t["ticker"], est["fiscal_period"])
            else:
                log.info("KR 컨센서스 없음: %s", t["ticker"])
        except Exception as exc:
            log.warning("KR 크롤링 실패 [%s]: %s", t["ticker"], exc)

    if us_tickers:
        try:
            session, crumb = _yahoo_crumb_session()
            for t in us_tickers:
                try:
                    est = _crawl_us_earnings(session, crumb, t["ticker"])
                    if est:
                        est["asset_name"] = t["asset_name"]
                        estimates.append(est)
                        log.info("US 크롤링 성공: %s (발표일 %s)", t["ticker"], est["report_date"])
                    else:
                        log.info("US 실적 일정 없음: %s", t["ticker"])
                except Exception as exc:
                    log.warning("US 크롤링 실패 [%s]: %s", t["ticker"], exc)
        except Exception as exc:
            log.warning("Yahoo Finance 세션 초기화 실패: %s", exc)

    for est in estimates:
        resp = requests.post(f"{BACKEND_URL}/api/watchlist/earnings", json=est, headers=auth, timeout=10)
        if not resp.ok:
            log.warning("실적 예상치 저장 실패 [%s]: %s", est["ticker"], resp.text[:200])

    context["ti"].xcom_push(key="estimates", value=estimates)
    log.info("실적 예상치 동기화 완료: %d건", len(estimates))


def add_earnings_to_calendar(**context) -> None:
    """저장된 실적 예상치를 캘린더 이벤트로 반영한다 (중복 방지)."""
    estimates = context["ti"].xcom_pull(key="estimates", task_ids="crawl_and_sync_earnings") or []
    estimates = [e for e in estimates if e.get("report_date")]
    if not estimates:
        log.info("캘린더에 추가할 실적 일정 없음")
        return

    token = _backend_login()
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    existing_resp = requests.get(f"{BACKEND_URL}/api/calendar/events", headers=auth, timeout=10)
    existing_tags: set[str] = set()
    if existing_resp.ok:
        for ev in existing_resp.json():
            m = re.search(r"\[EARN-([^\]]+)\]", ev.get("title", ""))
            if m:
                existing_tags.add(m.group(1))

    added = 0
    for est in estimates:
        tag = f"{est['ticker']}-{est['fiscal_period']}"
        if tag in existing_tags:
            continue

        report_date = datetime.fromisoformat(est["report_date"]).replace(tzinfo=KST, hour=9, minute=0)
        eps = est.get("eps_estimate")
        revenue = est.get("revenue_estimate")
        date_note = "발표 예정일(추정)" if est.get("is_date_estimated") else "발표 예정일(확정)"
        notes = (
            f"{date_note} · 컨센서스 EPS {eps:,.2f}" if eps is not None else date_note
        )
        if revenue is not None:
            notes += f" · 예상 매출 {revenue:,.0f} {est['currency']}"
        notes += f" · 출처: {est['source']}"

        payload = {
            "title": f"[EARN-{tag}] {est.get('asset_name', est['ticker'])} 실적발표",
            "event_type": "earnings",
            "ticker": est["ticker"],
            "start": report_date.isoformat(),
            "end": (report_date + timedelta(hours=1)).isoformat(),
            "notes": notes,
            "is_ai_recommended": False,
            "priority": "MEDIUM",
        }
        resp = requests.post(f"{BACKEND_URL}/api/calendar/events", json=payload, headers=auth, timeout=10)
        if resp.ok:
            added += 1
            log.info("✅ 캘린더 추가: %s", payload["title"])
        else:
            log.warning("❌ 캘린더 추가 실패 [%s]: %s", tag, resp.text[:200])

    log.info("완료: %d개 실적 이벤트 추가", added)


# ── DAG 정의 ─────────────────────────────────────────────────────────────────

default_args: dict = {
    "owner": "airflow",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="earnings_crawler",
    default_args=default_args,
    description="관심 종목(워치리스트)의 실적 예상치·발표일 크롤링 → InvestFlow 캘린더 반영",
    schedule_interval="0 22 * * *",  # 매일 07:00 KST (UTC 22:00)
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["earnings", "watchlist", "calendar", "scraping"],
    doc_md=__doc__,
) as dag:

    t_crawl = PythonOperator(
        task_id="crawl_and_sync_earnings",
        python_callable=crawl_and_sync_earnings,
        doc_md="관심 종목의 실적 예상치를 크롤링하여 백엔드에 저장합니다.",
    )

    t_add_calendar = PythonOperator(
        task_id="add_earnings_to_calendar",
        python_callable=add_earnings_to_calendar,
        doc_md="수집된 실적 발표(예정)일을 캘린더 이벤트로 추가합니다.",
    )

    t_crawl >> t_add_calendar
