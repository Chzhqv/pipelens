"""Flow CRUD."""

from tests.conftest import load_sample


def test_create_read_replace_delete(client):
    flow = load_sample("qa_simple.json")
    created = client.post("/api/flows", json=flow)
    assert created.status_code == 201
    assert created.json()["id"] == flow["id"]

    [listed] = client.get("/api/flows").json()
    assert listed["name"] == flow["name"] and listed["mode"] == "pipeline"
    assert listed["id"] == flow["id"] and listed["updated_at"] > 0

    saved = client.get(f"/api/flows/{flow['id']}").json()
    assert saved == created.json()
    saved["name"] = "Renamed"
    assert client.put(f"/api/flows/{flow['id']}", json=saved).json()["name"] == "Renamed"
    assert client.get(f"/api/flows/{flow['id']}").json()["name"] == "Renamed"

    assert client.delete(f"/api/flows/{flow['id']}").status_code == 204
    assert client.get(f"/api/flows/{flow['id']}").status_code == 404
    assert client.get("/api/flows").json() == []


def test_graph_errors_may_be_saved_but_bad_shapes_may_not(client):
    half_wired = load_sample("qa_simple.json")
    half_wired["edges"] = []
    assert client.post("/api/flows", json=half_wired).status_code == 201

    response = client.post("/api/flows", json={"schema_version": 1, "id": "x"})
    assert response.status_code == 422
    assert response.json()["errors"]


def test_conflicts_and_missing_flows(client):
    flow = load_sample("qa_simple.json")
    assert client.put(f"/api/flows/{flow['id']}", json=flow).status_code == 404
    client.post("/api/flows", json=flow)
    assert client.post("/api/flows", json=flow).status_code == 409
    assert client.put("/api/flows/other", json=flow).status_code == 422
    assert client.delete("/api/flows/other").status_code == 404


def test_collections(client):
    assert client.get("/api/collections").json() == []
    body = {"documents": [{"id": "1", "text": "one"}, {"id": "2", "text": "two", "meta": {"a": 1}}]}
    assert client.put("/api/collections/notes", json=body).json() == {"name": "notes", "count": 2}
    assert client.get("/api/collections").json() == [{"name": "notes", "count": 2}]
    assert client.put("/api/collections/.hidden", json=body).status_code == 422
    assert client.put("/api/collections/notes", json={"documents": [{"id": "1"}]}).status_code == 422
