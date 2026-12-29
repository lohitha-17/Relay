from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.logging_config import configure_logging
from backend.app.routers import dashboard, deliveries, endpoints, events, health

configure_logging()

app = FastAPI(title="Relay API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174", "http://127.0.0.1:5174"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(health.router)
app.include_router(dashboard.router)
app.include_router(endpoints.router)
app.include_router(events.router)
app.include_router(deliveries.router)
