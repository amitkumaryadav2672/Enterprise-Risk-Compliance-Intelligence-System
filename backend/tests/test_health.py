def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {
        "message": "Enterprise Risk Intelligence System is running!",
        "status": "success",
    }


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "healthy"
    assert body["app_name"] == "Enterprise Risk Intelligence System"


def test_db_health_endpoint(client):
    response = client.get("/health/db")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "healthy"
    assert body["database_dialect"] == "sqlite"
