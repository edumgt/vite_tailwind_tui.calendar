from datetime import date


def test_mangos_requires_auth(client):
    res = client.get("/api/bigtech/mangos")
    assert res.status_code == 401


def test_mangos_returns_nine_companies(auth_client, fake_db):
    # fetch_latest_earnings 는 상장사(6개)에 대해서만 fetchone 을 호출한다 (비상장 3곳은 건너뜀)
    for _ in range(6):
        fake_db.queue_fetchone(None)

    res = auth_client.get("/api/bigtech/mangos")

    assert res.status_code == 200
    body = res.json()
    names = [c["asset_name"] for c in body]
    assert names == [
        "Microsoft Corp.", "Apple Inc.", "NVIDIA Corp.", "Alphabet Inc.",
        "Meta Platforms Inc.", "Amazon.com Inc.", "Anthropic", "OpenAI", "SpaceX",
    ]
    assert all(c["earnings"] is None for c in body)
    public = body[:6]
    private = body[6:]
    assert all(c["outlook"]["level"] == "unknown" for c in public)
    assert all(c["outlook"]["level"] == "private" for c in private)
    assert all(c["ticker"] is None for c in private)
    assert all(c["market"] == "PRIVATE" for c in private)


def test_mangos_outlook_classification(auth_client, fake_db):
    fake_db.queue_fetchone({
        "fiscal_period": "2026-06-30", "report_date": date(2026, 7, 30), "is_date_estimated": True,
        "eps_estimate": 1.89, "revenue_estimate": 108900233640.0, "revenue_growth_yoy": 0.2066,
        "estimate_currency": "USD", "source": "yahoo", "estimate_updated_at": None,
    })
    for _ in range(5):
        fake_db.queue_fetchone(None)

    res = auth_client.get("/api/bigtech/mangos")

    assert res.status_code == 200
    msft = res.json()[0]
    assert msft["ticker"] == "MSFT"
    assert msft["earnings"]["revenue_growth_yoy"] == 0.2066
    assert msft["outlook"]["level"] == "high"
    assert msft["outlook"]["label"] == "AI 투자 확대 가능성 높음"
