# Copyright (c) 2026 AI Tech Interview authors. All rights reserved.
# Proprietary and confidential. See LICENSE in the project root.
"""FastAPI application entrypoint."""

from fastapi import FastAPI

from app.api import admin, auth, interviews, results, runs
from app.api.operations import Audit, router as operations
from app.api.errors import install_error_handlers


def create_app() -> FastAPI:
    app = FastAPI(title="AI Tech Interview API")
    install_error_handlers(app)
    app.add_middleware(Audit)
    app.include_router(operations)
    app.include_router(auth.router, prefix="/api")
    app.include_router(results.router)
    app.include_router(interviews.router, prefix="/api")
    app.include_router(runs.router)
    app.include_router(admin.router, prefix="/api")
    return app


app = create_app()
