"""Anthropic Claude API 기반 AI 추천 모듈.

structured outputs(json_schema)로 응답 형식을 강제하고, 스트리밍으로 토큰별
진행 상황을 SSE progress 콜백으로 전달한다.
"""
import json
from datetime import date
from typing import Awaitable, Callable

import anthropic

from .. import config

ProgressCallback = Callable[[dict], Awaitable[None]]

_client = anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)

RECOMMENDATION_SCHEMA = {
    "type": "object",
    "properties": {
        "recommendations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string", "description": "종목코드"},
                    "asset_name": {"type": "string", "description": "자산명 (한국어)"},
                    "action": {"type": "string", "enum": ["BUY", "SELL", "REBALANCE", "WATCH"]},
                    "category": {"type": "string", "description": "매수 또는 매도 또는 리밸런싱 또는 실적확인 또는 배당"},
                    "reason": {"type": "string", "description": "추천 이유 (한국어, 2-3문장, 구체적 근거 포함)"},
                    "suggested_date": {"type": "string", "description": "YYYY-MM-DD (오늘로부터 3~60일 이내 평일)"},
                    "priority": {"type": "string", "enum": ["HIGH", "MEDIUM", "LOW"]},
                },
                "required": ["ticker", "asset_name", "action", "category", "reason", "suggested_date", "priority"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["recommendations"],
    "additionalProperties": False,
}


def _build_prompts(portfolio: list[dict]) -> tuple[str, str]:
    today = date.today().isoformat()
    if portfolio:
        portfolio_text = "\n".join(
            f"- {p['asset_name']}({p['ticker']}): {p['quantity']}주 × 평균단가 {p['avg_price']:,} {p['currency']}"
            for p in portfolio
        )
    else:
        portfolio_text = "(포트폴리오 없음 — 일반적인 투자 추천 5개를 제공하세요)"

    system_prompt = (
        "당신은 한국의 개인 투자 비서 AI입니다. 반드시 5개의 추천을 생성하고, "
        "실제 시장 논리에 기반한 현실적인 근거를 한국어로 제시하세요. "
        "포트폴리오에 없는 종목도 추천할 수 있습니다."
    )

    user_prompt = f"""사용자의 포트폴리오를 분석하고 향후 투자 일정 5개를 제안하세요.

오늘 날짜: {today}

[사용자 포트폴리오]
{portfolio_text}"""

    return system_prompt, user_prompt


def _parse_result(text: str) -> dict:
    try:
        result = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("AI 응답에서 JSON을 찾을 수 없습니다") from exc
    if not isinstance(result.get("recommendations"), list):
        raise ValueError("잘못된 응답 형식")
    return result


async def generate_recommendations_stream(portfolio: list[dict], send_progress: ProgressCallback) -> dict:
    system_prompt, user_prompt = _build_prompts(portfolio)

    await send_progress({"type": "progress", "message": "Claude 모델 초기화 중...", "percent": 12})

    full_text = ""
    char_count = 0
    est_chars = 2500  # 투자 추천 5개 JSON 응답의 대략적인 문자 수

    async with _client.messages.stream(
        model=config.ANTHROPIC_MODEL,
        max_tokens=8192,
        thinking={"type": "adaptive"},
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": RECOMMENDATION_SCHEMA},
        },
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    ) as stream:
        await send_progress({"type": "progress", "message": "AI 추론 시작...", "percent": 15})

        async for text in stream.text_stream:
            full_text += text
            char_count += len(text)
            pct = min(15 + int((char_count / est_chars) * 79), 94)
            await send_progress({
                "type": "progress",
                "message": f"AI 추론 중... ({char_count}자 생성됨)",
                "percent": pct,
            })

        response = await stream.get_final_message()

    if response.stop_reason == "refusal":
        raise RuntimeError("AI가 요청을 처리할 수 없습니다 (정책상 거부됨)")

    await send_progress({"type": "progress", "message": "응답 분석 중...", "percent": 96})

    text = full_text or next((b.text for b in response.content if b.type == "text"), "")
    return _parse_result(text)


async def generate_recommendations(portfolio: list[dict]) -> dict:
    async def _log_progress(event: dict) -> None:
        if event.get("type") == "progress":
            print(f"[AI] {event.get('percent')}% {event.get('message')}")

    return await generate_recommendations_stream(portfolio, _log_progress)
