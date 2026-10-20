import time, uuid
import logging
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)

access_logger = logging.getLogger("access")

class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        request.state.request_id = rid
        # Short-circuit OPTIONS preflight to avoid hitting auth/validation logic
        if request.method == "OPTIONS":
            from .settings import settings

            origin = request.headers.get("origin", "")
            allowed = [o.strip() for o in (settings.ALLOW_ORIGINS or []) if str(o).strip()]
            # Cho phep goi khong co Origin (curl, server-to-server) di tiep.
            regex = getattr(settings, "ALLOW_ORIGIN_REGEX", None)
            ok_regex = False
            if origin and regex:
                import re as _re

                try:
                    ok_regex = bool(_re.fullmatch(regex, origin))
                except _re.error:
                    ok_regex = False
            if origin and origin not in allowed and not ok_regex:
                # Truoc day cho qua roi de request that bi chan im lang -> rat kho
                # doan. Tu choi ngay va noi ro phai lam gi.
                access_logger.warning(
                    "rid=%s CORS tu choi origin %r — them vao ALLOW_ORIGINS neu hop le "
                    "(dang cho phep: %s)", rid, origin, ", ".join(allowed) or "(trong)",
                )
                return Response(
                    status_code=403,
                    content=(
                        f"CORS: origin {origin} chua duoc phep goi Sun. "
                        f"Lien he quan tri de them origin nay vao ALLOW_ORIGINS."
                    ),
                    media_type="text/plain; charset=utf-8",
                )
            from .security import CORS_ALLOW_METHODS

            headers = {
                "access-control-allow-origin": origin or "*",
                "access-control-allow-methods": ",".join(CORS_ALLOW_METHODS),
                "access-control-allow-headers": request.headers.get("access-control-request-headers", "Authorization,Content-Type"),
                "access-control-max-age": "600",
            }
            response = Response(status_code=200, headers=headers)
            access_logger.info(
                "rid=%s %s %s %s %sms",
                rid,
                request.method,
                request.url.path,
                response.status_code,
                0,
            )
            return response
        start = time.time()
        response: Response = await call_next(request)
        dur = int((time.time()-start)*1000)
        response.headers["x-request-id"] = rid
        # access log gọn
        # (Bài 3 sẽ ghi DB; ở đây chỉ in console)
        access_logger.info(
            "rid=%s %s %s %s %sms",
            rid,
            request.method,
            request.url.path,
            response.status_code,
            dur,
        )
        return response
