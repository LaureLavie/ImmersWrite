"""Lancer depuis backend/ : python -m pytest -q   (aucune clé API nécessaire)"""
import os

os.environ.update(DATABASE_URL="sqlite:///./test_ai.db", SECRET_KEY="test" * 10,
                  MAIL_USERNAME="t", MAIL_PASSWORD="t", MAIL_FROM="t@example.com",
                  MAIL_SERVER="localhost")

from fastapi.testclient import TestClient

import main
import models
from database import SessionLocal
from services.ai.base import AudioStatus


class FakeImage:
    async def generate(self, prompt):
        return b"png"


class FakeAudio:
    async def start(self, prompt):
        return "task-1"

    async def status(self, task_id):
        return AudioStatus("done", "https://exemple.test/a.mp3")


async def fake_upload(data, resource_type):
    return f"https://cdn.test/{resource_type}"


async def fake_download(url):
    return b"mp3"


def test_generation(monkeypatch):
    models.Base.metadata.drop_all(main.engine)
    models.Base.metadata.create_all(main.engine)
    db = SessionLocal()
    user = models.User(email="a@example.com", hashed_password="x", role="auteur")
    db.add(user); db.commit()
    book = models.Book(user_id=user.id, title="T", author="A", slug="t")
    db.add(book); db.commit()
    chapter = models.Chapter(book_id=book.id, order=1, title="C")
    db.add(chapter); db.commit()

    monkeypatch.setattr(main, "get_image_provider", lambda: FakeImage())
    monkeypatch.setattr(main, "get_audio_provider", lambda: FakeAudio())
    monkeypatch.setattr(main.storage, "upload", fake_upload)
    monkeypatch.setattr(main.storage, "download", fake_download)
    main.app.dependency_overrides[main.require_auteur] = lambda: user
    db.refresh(user)
    client = TestClient(main.app)
    body = {"prompt": "forêt", "chapter_id": chapter.id}

    assert client.post("/images/generate", json=body).json()["url"] == "https://cdn.test/image"
    assert client.post("/images/generate", json={**body, "chapter_id": 999}).status_code == 404
    assert client.post("/audio/generate", json=body).status_code == 202
    done = client.get("/audio/status/task-1").json()
    assert done == {"state": "done", "url": "https://cdn.test/video"}
    db.refresh(chapter)
    assert chapter.sound_url == "https://cdn.test/video"
