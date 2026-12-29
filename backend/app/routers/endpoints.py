from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import WebhookEndpoint
from backend.app.schemas.endpoints import EndpointCreate, EndpointRead

router = APIRouter(prefix="/api/v1/endpoints", tags=["endpoints"])


@router.post("", response_model=EndpointRead, status_code=status.HTTP_201_CREATED)
def create_endpoint(
    endpoint_data: EndpointCreate, session: Session = Depends(get_db)
) -> WebhookEndpoint:
    endpoint = WebhookEndpoint(name=endpoint_data.name, url=endpoint_data.url)
    session.add(endpoint)
    session.commit()
    session.refresh(endpoint)
    return endpoint


@router.get("", response_model=list[EndpointRead])
def list_endpoints(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> list[WebhookEndpoint]:
    return list(
        session.scalars(
            select(WebhookEndpoint)
            .order_by(WebhookEndpoint.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
    )
