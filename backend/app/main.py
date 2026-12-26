from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import admin, conversations, files, internal, me, money, requests, webhooks
from app.config import settings

app = FastAPI(title="Event Partner")
# only our portal may call the API from a browser
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings().frontend_url],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
for part in (webhooks, me, requests, files, conversations, money, admin, internal):
    app.include_router(part.router, prefix="/api/v1")


@app.get("/health")
def health() -> dict:
    return {"ok": True}
