from datetime import date


def test_list_watchlist_requires_auth(client):
    res = client.get("/api/watchlist")
    assert res.status_code == 401


def test_list_watchlist(auth_client, fake_db):
    fake_db.queue_fetchall([{
        "id": 1, "ticker": "005930", "asset_name": "삼성전자", "market": "KR", "notes": "메모",
        "fiscal_period": "2026.06", "report_date": date(2026, 8, 14), "is_date_estimated": True,
        "eps_estimate": 3500.0, "revenue_estimate": 75000000.0, "estimate_currency": "KRW",
        "source": "naver", "estimate_updated_at": None,
    }])

    res = auth_client.get("/api/watchlist")

    assert res.status_code == 200
    body = res.json()[0]
    assert body["ticker"] == "005930"
    assert body["earnings"]["fiscal_period"] == "2026.06"
    assert body["earnings"]["report_date"] == "2026-08-14"
    assert body["earnings"]["eps_estimate"] == 3500.0


def test_list_watchlist_without_earnings(auth_client, fake_db):
    fake_db.queue_fetchall([{
        "id": 2, "ticker": "AAPL", "asset_name": "Apple Inc.", "market": "US", "notes": None,
        "fiscal_period": None, "report_date": None, "is_date_estimated": None,
        "eps_estimate": None, "revenue_estimate": None, "estimate_currency": None,
        "source": None, "estimate_updated_at": None,
    }])

    res = auth_client.get("/api/watchlist")

    assert res.status_code == 200
    assert res.json()[0]["earnings"] is None


def test_add_watchlist_item(auth_client, fake_db):
    fake_db.queue_fetchone({"id": 42})

    res = auth_client.post("/api/watchlist", json={
        "ticker": "NVDA", "asset_name": "NVIDIA", "market": "US",
    })

    assert res.status_code == 201
    assert res.json() == {"id": 42}


def test_add_watchlist_item_missing_fields(auth_client):
    res = auth_client.post("/api/watchlist", json={"ticker": "NVDA"})
    assert res.status_code == 400


def test_delete_watchlist_item(auth_client, fake_db):
    res = auth_client.delete("/api/watchlist/5")
    assert res.status_code == 200
    assert res.json() == {"message": "삭제 완료"}
    query, params = fake_db.queries[-1]
    assert params == (5, 1)


def test_list_all_tickers(auth_client, fake_db):
    fake_db.queue_fetchall([
        {"ticker": "005930", "market": "KR", "asset_name": "삼성전자"},
        {"ticker": "AAPL", "market": "US", "asset_name": "Apple Inc."},
    ])

    res = auth_client.get("/api/watchlist/tickers")

    assert res.status_code == 200
    assert res.json() == [
        {"ticker": "005930", "market": "KR", "asset_name": "삼성전자"},
        {"ticker": "AAPL", "market": "US", "asset_name": "Apple Inc."},
    ]


def test_upsert_earnings_estimate(auth_client, fake_db):
    fake_db.queue_fetchone({"id": 7})

    res = auth_client.post("/api/watchlist/earnings", json={
        "ticker": "005930", "market": "KR", "asset_name": "삼성전자",
        "fiscal_period": "2026.06", "report_date": "2026-08-14",
        "is_date_estimated": True, "eps_estimate": 3500.0,
        "revenue_estimate": 75000000.0, "currency": "KRW", "source": "naver",
    })

    assert res.status_code == 201
    assert res.json() == {"id": 7}
