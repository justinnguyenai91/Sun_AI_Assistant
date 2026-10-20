from fastapi import Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from .settings import settings

# Mot nguon duy nhat cho ca CORSMiddleware lan RequestIDMiddleware (cat ngan preflight
# truoc khi toi CORSMiddleware) — truoc day hai noi lech nhau va cung thieu DELETE nen
# FE MES khong xoa duoc hoi thoai (trinh duyet chan preflight). Khong them PUT/PATCH/"*".
CORS_ALLOW_METHODS = ["GET", "POST", "DELETE", "OPTIONS"]

def attach_cors(app):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOW_ORIGINS,
        allow_origin_regex=settings.ALLOW_ORIGIN_REGEX,
        allow_credentials=True,
        allow_methods=CORS_ALLOW_METHODS,
        allow_headers=["*"],
    )

def require_bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing Bearer token")
    key = authorization.split(" ",1)[1]
    if key not in settings.API_KEYS:
        raise HTTPException(403, "Invalid API key")
    return key
