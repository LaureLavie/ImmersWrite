import os
os.environ.setdefault("DATABASE_URL", "sqlite:////tmp/securite.db")
os.environ.setdefault("SECRET_KEY", "cle-de-test-suffisamment-longue-123456")
os.environ.setdefault("MAIL_USERNAME", "a@example.com")
os.environ.setdefault("MAIL_PASSWORD", "x")
os.environ.setdefault("MAIL_FROM", "a@example.com")
os.environ.setdefault("MAIL_SERVER", "localhost")

from fastapi.testclient import TestClient
import main, models, utils
from database import SessionLocal

client = TestClient(main.app)


def test_brouillons_et_jetons():
    main.app.dependency_overrides.clear()  # pas d'utilisateur simulé par un autre test
    db = SessionLocal()
    user = models.User(email="s@example.com", hashed_password="x", role="auteur", is_confirmed=True)
    book = models.Book(user=user, title="T", author="A", slug="secu", is_published=True)
    book.chapters = [models.Chapter(order=1, title="secret", content="brouillon")]
    db.add(book)
    db.commit()
    try:
        assert client.get("/books/secu").json()["chapters"] == []
        assert client.get("/books/secu/chapters/1/comments").status_code == 404
        jeton = utils.generate_reset_token("s@example.com")
        res = client.get("/author/project", headers={"Authorization": f"Bearer {jeton}"})
        assert res.status_code == 401
    finally:
        db.delete(book)
        db.delete(user)
        db.commit()
        db.close()
