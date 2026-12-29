from fastapi import APIRouter, HTTPException
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.config import get_settings
from backend.app.database import SessionLocal

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready")
def ready() -> dict[str, str]:
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
        with Redis.from_url(get_settings().redis_url) as redis_client:
            redis_client.ping()
    except (SQLAlchemyError, RedisError) as error:
        raise HTTPException(status_code=503, detail="A required service is unavailable") from error
    return {"status": "ready"}
