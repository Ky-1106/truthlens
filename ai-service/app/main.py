from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import health, internal
from app.config import SERVICE_NAME, SERVICE_VERSION, get_settings
from app.errors import ServiceError

log = logging.getLogger(SERVICE_NAME)


def _error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "message": message})


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app = FastAPI(
        title="TruthLens AI Service",
        version=SERVICE_VERSION,
        description="Internal media-analysis service. Not exposed to the public internet.",
    )

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, exc: ServiceError) -> JSONResponse:
        return _error(exc.code, exc.message, exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
        return _error("INVALID_REQUEST", "The request is malformed or missing a required part.", 400)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.error("Unexpected failure (%s)", type(exc).__name__, exc_info=exc)  # type only: no file data
        return _error("INTERNAL_ERROR", "Unexpected server error.", 500)

    app.include_router(health.router)
    app.include_router(internal.router)

    if not settings.internal_api_token:
        log.warning("AI_INTERNAL_API_TOKEN is empty: internal endpoints are unauthenticated (dev only)")
    log.info("AI service initialised (inference mode: %s, real model loaded: no)", settings.inference_mode)
    return app


app = create_app()
