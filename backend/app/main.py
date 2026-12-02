from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.ai import router as ai_router
from app.api.auth import router as auth_router
from app.api.complaints import router as complaints_router
from app.api.connections import router as connections_router
from app.api.escalations import router as escalations_router
from app.api.media import router as media_router
from app.api.reminders import router as reminders_router
from app.api.submissions import router as submissions_router
from app.config import get_settings

settings = get_settings()

app = FastAPI(title="JanAwaz API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(auth_router)
app.include_router(connections_router)
app.include_router(complaints_router)
app.include_router(ai_router)
app.include_router(media_router)
app.include_router(submissions_router)
app.include_router(reminders_router)
app.include_router(escalations_router)
