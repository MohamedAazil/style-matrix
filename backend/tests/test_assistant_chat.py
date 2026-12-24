"""Chat stylist: tool loop, mock intents, persistence, streaming, limits and ownership."""
import json
import sys
import types

from sqlalchemy import text

from app import entitlements, services
from app.crud import get_user
from app.database import engine
from app.models import ChatMessage, UserSettings
from conftest import as_user


ALICE = as_user("alice")


def chat(client, message, headers=ALICE, **extra):
    return client.post("/api/assistant/chat", json={"message": message, **extra}, headers=headers)


def outfit_fixture(wardrobe, monkeypatch):
    by_slot = wardrobe["by_slot"]
    outfits = [
        {"score": 0.91, "outfit": {"top": {"id": by_slot["top"][1], "url": "u"}, "bottom": {"id": by_slot["bottom"][1], "url": "u"},
                                   "shoes": {"id": by_slot["shoes"][1], "url": "u"}}},
        {"score": 0.84, "outfit": {"top": {"id": by_slot["top"][0], "url": "u"}, "bottom": {"id": by_slot["bottom"][0], "url": "u"}}},
    ]
    calls = []

    def fake_suggest(**kwargs):
        calls.append(kwargs)
        return outfits

    monkeypatch.setattr(services, "suggest_outfit_from_text", fake_suggest)
    return calls


def test_greeting_answers_without_tools(client):
    response = chat(client, "hi")
    assert response.status_code == 200
    body = response.json()
    assert "stylist" in body["message"]["content"].lower()
    assert body["message"]["tools"] == []
    assert body["message"]["provider"] == "mock"
    assert body["conversation"]["title"] == "hi"


def test_outfit_request_uses_weather_and_suggestions(seeded_wardrobe, client, monkeypatch):
    calls = outfit_fixture(seeded_wardrobe, monkeypatch)
    response = chat(client, "What should I wear to dinner tonight?", weather={"temperature": 9, "condition": "rain"})
    assert response.status_code == 200
    message = response.json()["message"]

    assert calls[0]["user_id"] == "alice"
    assert calls[0]["weather"] == {"temperature": 9.0, "condition": "rain"}
    assert calls[0]["personalize"] is True
    assert set(message["tools"]) == {"get_weather", "suggest_outfits"}
    first = message["outfits"][0]
    by_slot = seeded_wardrobe["by_slot"]
    assert first["kind"] == "suggestion"
    assert first["item_ids"] == [by_slot["top"][1], by_slot["bottom"][1], by_slot["shoes"][1]]
    assert f"[item:{by_slot['top'][1]}]" in message["content"]
    assert "9°C" in message["content"]
    item = message["items"][str(by_slot["top"][1])]
    assert item["name"] == "Blue oxford shirt" and item["slot"] == "top"


def test_suggestions_respect_personalization_setting(seeded_wardrobe, client, db, monkeypatch):
    calls = outfit_fixture(seeded_wardrobe, monkeypatch)
    db.add(UserSettings(user_id=seeded_wardrobe["user_db_id"], personalization_enabled=False))
    db.commit()
    chat(client, "Outfit for brunch")
    assert calls[0]["personalize"] is False


def test_saved_location_weather(seeded_wardrobe, client, db, monkeypatch, weather):
    calls = outfit_fixture(seeded_wardrobe, monkeypatch)
    db.add(UserSettings(user_id=seeded_wardrobe["user_db_id"], latitude=48.85, longitude=2.35, location_name="Paris"))
    db.commit()
    weather.temperature = 4.0
    weather.weather_code = 71
    chat(client, "what's the weather like?")
    assert calls[0]["weather"] == {"temperature": 4.0, "condition": "snow"}


def test_search_finds_matching_items(seeded_wardrobe, client):
    message = chat(client, "Do I have anything navy?").json()["message"]
    names = {item["name"] for item in message["items"].values()}
    assert names == {"Navy sweater", "Navy blazer"}
    assert message["tools"] == ["search_wardrobe"]
    assert "2 matching pieces" in message["content"]


def test_search_by_slot(seeded_wardrobe, client):
    message = chat(client, "show me my shoes").json()["message"]
    assert {item["name"] for item in message["items"].values()} == {"White sneakers", "Brown boots"}


def test_wear_stats(seeded_wardrobe, client):
    tee = seeded_wardrobe["by_slot"]["top"][0]
    jeans = seeded_wardrobe["by_slot"]["bottom"][0]
    for _ in range(2):
        client.post("/api/wardrobe/wear-today", json={"item_ids": [tee, jeans]}, headers=ALICE)
    message = chat(client, "What haven't I worn yet?").json()["message"]
    assert message["tools"] == ["get_wear_stats"]
    assert "4 wears across 11 pieces" in message["content"]
    assert f"[item:{tee}]" in message["content"]
    assert "9 never worn" in message["content"]


def test_log_wear_by_id(seeded_wardrobe, client, last_worn):
    tee = seeded_wardrobe["by_slot"]["top"][0]
    jeans = seeded_wardrobe["by_slot"]["bottom"][0]
    message = chat(client, f"I wore #{tee} and #{jeans} today").json()["message"]
    assert message["tools"] == ["log_wear"]
    worn = [outfit for outfit in message["outfits"] if outfit["kind"] == "worn"]
    assert worn[0]["item_ids"] == [tee, jeans] and worn[0]["outfit_key"]
    assert last_worn(tee) is not None
    # The usual undo works on the key the chat returns
    assert client.post("/api/wardrobe/undo-wear", json={"outfit_key": worn[0]["outfit_key"]}, headers=ALICE).status_code == 200
    assert last_worn(tee) is None


def test_log_wear_without_ids_asks_which(seeded_wardrobe, client, last_worn):
    message = chat(client, "I wore my white sneakers").json()["message"]
    assert message["tools"] == ["search_wardrobe"]
    assert "Which of these did you wear?" in message["content"]
    assert all(last_worn(item_id) is None for item_id in seeded_wardrobe["ids"])


def test_log_wear_refuses_other_users_items(seeded_wardrobe, client, add_item, last_worn):
    other = add_item("bob")
    message = chat(client, f"I wore #{other}").json()["message"]
    assert "couldn't finish" in message["content"]
    assert last_worn(other) is None
    assert str(other) not in message["items"]


def test_conversation_history_and_management(seeded_wardrobe, client):
    first = chat(client, "Do I have anything navy?").json()
    conversation_id = first["conversation"]["id"]
    second = chat(client, "show me my shoes", conversation_id=conversation_id).json()
    assert second["conversation"]["id"] == conversation_id

    listing = client.get("/api/assistant/conversations", headers=ALICE).json()["results"]
    assert [c["id"] for c in listing] == [conversation_id]
    assert listing[0]["preview"]

    detail = client.get(f"/api/assistant/conversations/{conversation_id}", headers=ALICE).json()
    roles = [m["role"] for m in detail["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][1]["tools"] == ["search_wardrobe"]
    assert detail["messages"][1]["items"]

    renamed = client.patch(f"/api/assistant/conversations/{conversation_id}", json={"title": "Navy things"}, headers=ALICE)
    assert renamed.json()["title"] == "Navy things"

    # Nobody else can read, write to or delete it
    bob = as_user("bob")
    assert client.get(f"/api/assistant/conversations/{conversation_id}", headers=bob).status_code == 404
    assert chat(client, "hi", headers=bob, conversation_id=conversation_id).status_code == 404
    assert client.delete(f"/api/assistant/conversations/{conversation_id}", headers=bob).status_code == 404
    assert client.get("/api/assistant/conversations", headers=bob).json()["results"] == []

    assert client.delete(f"/api/assistant/conversations/{conversation_id}", headers=ALICE).status_code == 200
    assert client.get(f"/api/assistant/conversations/{conversation_id}", headers=ALICE).status_code == 404


def test_create_empty_conversation(client):
    created = client.post("/api/assistant/conversations", json={}, headers=ALICE)
    assert created.status_code == 201
    assert created.json()["title"] == "New chat"
    detail = client.get(f"/api/assistant/conversations/{created.json()['id']}", headers=ALICE).json()
    assert detail["messages"] == []


def test_earlier_turns_reach_the_model(seeded_wardrobe, client, monkeypatch):
    from app.providers import llm

    seen = []
    original = llm.run_tool_loop

    def spy(messages, *args, **kwargs):
        seen.append(messages)
        return original(messages, *args, **kwargs)

    monkeypatch.setattr(llm, "run_tool_loop", spy)
    conversation_id = chat(client, "Do I have anything navy?").json()["conversation"]["id"]
    chat(client, "and shoes?", conversation_id=conversation_id)
    history = seen[1]
    assert [m["role"] for m in history] == ["user", "assistant", "user"]
    assert history[0]["content"] == "Do I have anything navy?"
    assert "[item:" in history[1]["content"]


def test_tool_messages_are_persisted(seeded_wardrobe, client, db):
    chat(client, "Do I have anything navy?")
    rows = db.query(ChatMessage).order_by(ChatMessage.id).all()
    assert [row.role for row in rows] == ["user", "assistant", "tool", "assistant"]
    assert rows[1].tool_calls[0]["name"] == "search_wardrobe"
    assert rows[2].tool_name == "search_wardrobe"
    assert rows[3].item_ids


def test_stream_sends_progress_then_reply(seeded_wardrobe, client, monkeypatch):
    outfit_fixture(seeded_wardrobe, monkeypatch)
    response = client.post("/api/assistant/chat/stream", json={"message": "Outfit for the office"}, headers=ALICE)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    for block in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    names = [name for name, _ in events]
    assert names[0] == "conversation" and names[-1] == "done"
    assert ("tool", {"name": "suggest_outfits", "label": "Putting outfits together"}) in events
    reply = next(data for name, data in events if name == "message")
    assert reply["message"]["outfits"][0]["kind"] == "suggestion"
    assert reply["conversation"]["title"] == "Outfit for the office"


def test_daily_message_limit(client, db):
    user = get_user(db, "alice")
    entitlements.increment_usage(db, user, "chat_messages", 20)
    response = chat(client, "hi")
    assert response.status_code == 402
    assert response.json()["detail"]["metric"] == "chat_messages"
    assert client.post("/api/assistant/chat/stream", json={"message": "hi"}, headers=ALICE).status_code == 402
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM chat_messages")).scalar_one() == 0


def test_pro_users_have_no_message_limit(client, db, make_pro):
    make_pro("alice")
    user = get_user(db, "alice")
    entitlements.increment_usage(db, user, "chat_messages", 50)
    assert chat(client, "hi").status_code == 200


def test_validation(client):
    assert chat(client, "").status_code == 422
    assert chat(client, "   ").status_code == 400
    assert chat(client, "x" * 2001).status_code == 422


def test_feature_flag(client, monkeypatch):
    monkeypatch.setenv("FEATURE_CHAT_STYLIST", "false")
    assert chat(client, "hi").status_code == 404
    assert client.get("/api/assistant/conversations", headers=ALICE).status_code == 404


def fake_openai(monkeypatch, replies):
    """An OpenAI SDK stand-in that answers with `replies` in order and records requests."""
    captured = []
    module = types.ModuleType("openai")

    class OpenAIError(Exception):
        pass

    class Completions:
        def create(self, **request):
            captured.append(request)
            content, calls = replies[len(captured) - 1]
            tool_calls = [
                types.SimpleNamespace(id=f"call_{index}", function=types.SimpleNamespace(name=name, arguments=json.dumps(args)))
                for index, (name, args) in enumerate(calls)
            ]
            message = types.SimpleNamespace(content=content, tool_calls=tool_calls or None)
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message, finish_reason="tool_calls" if calls else "stop")])

    class OpenAI:
        def __init__(self, **options):
            self.chat = types.SimpleNamespace(completions=Completions())

    module.OpenAI = OpenAI
    module.OpenAIError = OpenAIError
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "secret")
    monkeypatch.setenv("LLM_MODEL", "configured-model")
    return captured


def test_live_provider_runs_the_same_tools(seeded_wardrobe, client, monkeypatch):
    navy = seeded_wardrobe["by_slot"]["top"][2]
    captured = fake_openai(monkeypatch, [
        (None, [("search_wardrobe", {"query": "navy", "slot": "top"})]),
        (f"Your [item:{navy}] works well. [item:999999] is not yours.", []),
    ])
    message = chat(client, "anything navy on top?").json()["message"]
    assert message["provider"] == "openai"
    assert message["tools"] == ["search_wardrobe"]
    assert list(message["items"]) == [str(navy)]
    assert message["item_ids"] == [navy]
    tool_result = json.loads(captured[1]["messages"][-1]["content"])
    assert [item["name"] for item in tool_result["items"]] == ["Navy sweater"]
    assert captured[0]["model"] == "configured-model"
    assert "[item:ID]" in captured[0]["messages"][0]["content"]


def test_live_model_that_never_answers_gets_a_written_reply(seeded_wardrobe, client, monkeypatch):
    fake_openai(monkeypatch, [(None, [("get_wear_stats", {})])] * 6)
    message = chat(client, "stats please").json()["message"]
    assert "wears across 11 pieces" in message["content"]
