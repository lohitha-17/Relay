import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models import Delivery, DeliveryAttempt, Event, WebhookEndpoint  # noqa: F401


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def override_get_db():
        with TestingSession() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr("backend.app.routers.events.deliver_webhook.delay", lambda _: None)
    monkeypatch.setattr("backend.app.routers.deliveries.deliver_webhook.delay", lambda _: None)
    monkeypatch.setattr("backend.app.database.SessionLocal", TestingSession)
    monkeypatch.setattr("backend.app.services.delivery_service.SessionLocal", TestingSession)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()
