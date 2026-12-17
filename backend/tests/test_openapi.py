def test_openapi_json_answers(client):
    """A tuple written as "items: [...]" in a model once made this answer 500."""
    response = client.get("/openapi.json")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "/api/imports/{import_id}/tour" in body["paths"]
    option = body["components"]["schemas"]["TourStop"]["properties"]["option"]["anyOf"][0]
    assert option["prefixItems"] == [{"type": "integer"}, {"type": "integer"}] and option["maxItems"] == 2
