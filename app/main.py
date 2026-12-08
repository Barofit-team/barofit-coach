from app.api.credential_middleware import (
    CredentialCleanupMiddleware,
)

from fastapi import FastAPI

from app.api.health import (
    router as health_router,
)

from app.api.chat import (
    router as chat_router,
)

from app.config import get_settings


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "MCP-based personalized AI workout coaching service"
    ),
)

app.add_middleware(
    CredentialCleanupMiddleware
)

app.include_router(health_router)
app.include_router(chat_router)


@app.get("/", tags=["Root"])
async def root():
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "description": "Barofit MCP AI Coaching Agent",
        "docs": "/docs",
        "health": "/health",
        "chat": "/api/v1/chat",
    }


# STEP 27: Recover interrupted usage reservations
from app.services.usage_runtime import install_usage_recovery

install_usage_recovery(app)
