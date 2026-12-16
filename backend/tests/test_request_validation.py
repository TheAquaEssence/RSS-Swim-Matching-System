"""File selection must reject malformed requests before opening a picker."""

import pytest
from fastapi.testclient import TestClient

from backend.server import app


@pytest.mark.parametrize("body", ["null", "[]", '{"purpose": ["classes"]}'], ids=["null", "array", "purpose"])
def test_pick_file_rejects_invalid_body(body):
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/api/pick_file", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 400
