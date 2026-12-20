import json

import pytest
from fastapi.testclient import TestClient

from app import db
from app import ai
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "clinic.db")
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_seeded_schedule(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    doctors = client.get("/api/doctors").json()
    assert len(doctors) == 3
    assert any("Karim" in doctor["name_en"] for doctor in doctors)
    assert client.get("/api/slots").json()


def test_document_upload_search_and_delete(client):
    response = client.post(
        "/api/documents",
        files={"file": ("clinic.md", b"Clinic opening hours are 9 am to 5 pm.", "text/markdown")},
    )
    assert response.status_code == 201
    assert response.json()["chunk_count"] == 1
    assert client.get("/api/documents").json()[0]["filename"] == "clinic.md"

    from app.retrieval import search_documents

    assert search_documents("opening hours")[0]["content"].startswith("Clinic opening hours")
    assert client.delete(f"/api/documents/{response.json()['id']}").status_code == 204
    assert search_documents("opening hours") == []


@pytest.mark.parametrize(
    ("filename", "content", "expected_status"),
    [
        ("guide.exe", b"not allowed", 415),
        ("guide.pdf", b"not a pdf", 415),
        ("guide.txt", b"\xff", 415),
    ],
)
def test_rejects_unsupported_or_malformed_documents(client, filename, content, expected_status):
    response = client.post("/api/documents", files={"file": (filename, content)})
    assert response.status_code == expected_status


def test_chat_requires_a_real_provider_key(client, monkeypatch):
    monkeypatch.setattr("app.ai.AI_API_KEY", "")
    response = client.post("/api/chat", json={"message": "Hello", "language": "en"})
    assert response.status_code == 503
    assert "AI_API_KEY" in response.json()["detail"]


def test_chat_creates_a_proposal_but_booking_needs_confirmation(client, monkeypatch):
    slot = client.get("/api/slots").json()[0]
    monkeypatch.setattr(
        "app.main.complete_json",
        lambda messages: {
            "answer": "I found a time. Please confirm it.",
            "citations": [],
            "booking": {"slot_id": slot["id"], "reason": "checkup"},
        },
    )
    response = client.post("/api/chat", json={"message": "Book this time", "language": "en"})
    assert response.status_code == 200
    proposal = response.json()["booking_proposal"]
    assert proposal["id"]
    with db.read_connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 0

    confirmation = client.post(
        f"/api/bookings/{proposal['id']}/confirm",
        json={"patient_name": "A Patient", "patient_phone": "+201234567890"},
    )
    assert confirmation.status_code == 200
    assert confirmation.json()["status"] == "confirmed"
    with db.read_connection() as connection:
        appointment = connection.execute(
            "SELECT patient_name FROM appointments WHERE id = ?",
            (confirmation.json()["reference"],),
        ).fetchone()
    assert appointment["patient_name"] == "A Patient"


def test_confirming_same_proposal_is_idempotent(client, monkeypatch):
    slot = client.get("/api/slots").json()[0]
    monkeypatch.setattr(
        "app.main.complete_json",
        lambda messages: {
            "answer": "Confirm the time to book.",
            "citations": [],
            "booking": {"slot_id": slot["id"], "reason": ""},
        },
    )
    proposal = client.post("/api/chat", json={"message": "Book it"}).json()["booking_proposal"]
    payload = {"patient_name": "A Patient", "patient_phone": "+201234567890"}
    first = client.post(f"/api/bookings/{proposal['id']}/confirm", json=payload).json()
    second = client.post(f"/api/bookings/{proposal['id']}/confirm", json=payload).json()
    assert first == second


def test_expired_proposal_cannot_be_confirmed(client, monkeypatch):
    slot = client.get("/api/slots").json()[0]
    monkeypatch.setattr(
        "app.main.complete_json",
        lambda messages: {"answer": "Please confirm.", "citations": [], "booking": {"slot_id": slot["id"]}},
    )
    proposal = client.post("/api/chat", json={"message": "Book this slot"}).json()["booking_proposal"]
    with db.transaction() as connection:
        connection.execute(
            "UPDATE booking_proposals SET expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (proposal["id"],),
        )
    response = client.post(
        f"/api/bookings/{proposal['id']}/confirm",
        json={"patient_name": "A Patient", "patient_phone": "+201234567890"},
    )
    assert response.status_code == 410
    with db.read_connection() as connection:
        assert connection.execute(
            "SELECT state FROM booking_proposals WHERE id = ?", (proposal["id"],)
        ).fetchone()["state"] == "expired"


def test_stream_endpoint_returns_server_sent_events(client, monkeypatch):
    monkeypatch.setattr(
        "app.main.complete_json",
        lambda messages: {"answer": "Hello", "citations": [], "booking": None},
    )
    response = client.post("/api/chat/stream", json={"message": "Hello"})
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert "event: response" in response.text
    assert json.loads(response.text.split("event: response\ndata: ", 1)[1].split("\n", 1)[0])["answer"] == "Hello"


def test_static_chat_assets_are_served(client):
    assert "Clinic Companion" in client.get("/").text
    assert client.get("/style.css").status_code == 200
    assert client.get("/app.js").status_code == 200


def test_competing_booking_proposals_cannot_double_book(client, monkeypatch):
    slot = client.get("/api/slots").json()[0]
    monkeypatch.setattr(
        "app.main.complete_json",
        lambda messages: {"answer": "Please confirm.", "citations": [], "booking": {"slot_id": slot["id"]}},
    )
    proposals = [
        client.post("/api/chat", json={"message": "Book this slot"}).json()["booking_proposal"]
        for _ in range(2)
    ]
    payload = {"patient_name": "A Patient", "patient_phone": "+201234567890"}
    assert client.post(f"/api/bookings/{proposals[0]['id']}/confirm", json=payload).status_code == 200
    conflict = client.post(f"/api/bookings/{proposals[1]['id']}/confirm", json=payload)
    assert conflict.status_code == 409


def test_rejects_blank_messages_and_invalid_phone_numbers(client):
    assert client.post("/api/chat", json={"message": "   "}).status_code == 422
    assert client.post(
        "/api/bookings/not-a-proposal/confirm",
        json={"patient_name": "A Patient", "patient_phone": "------"},
    ).status_code == 422


def test_gemini_compatible_chat_request_uses_configured_endpoint(monkeypatch):
    observed = {}

    class FakeResponse:
        is_error = False

        def json(self):
            return {"choices": [{"message": {"content": '{"answer":"hello"}'}}]}

    def fake_post(url, **kwargs):
        observed["url"] = url
        observed.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr(ai, "AI_API_KEY", "test-key")
    monkeypatch.setattr(ai, "AI_BASE_URL", "https://example.test/v1beta/openai")
    monkeypatch.setattr(ai, "AI_MODEL", "gemini-helium")
    monkeypatch.setattr(ai.httpx, "post", fake_post)

    assert ai.complete_json([{"role": "user", "content": "hello"}]) == {"answer": "hello"}
    assert observed["url"] == "https://example.test/v1beta/openai/chat/completions"
    assert observed["headers"]["Authorization"] == "Bearer test-key"
    assert observed["json"]["model"] == "gemini-helium"
