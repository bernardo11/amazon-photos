"""FastAPI App Shell bound strictly to 127.0.0.1, with DNS-rebinding, CSRF, and CSP defenses."""

from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from amazon_photos_toolkit import __version__
from amazon_photos_toolkit.core.catalog import get_workspace_paths
from amazon_photos_toolkit.core.client import NODE_ID_RE, MediaClient
from amazon_photos_toolkit.core.context import AppContext
from amazon_photos_toolkit.core.db import CoreStore
from amazon_photos_toolkit.core.registry import ModuleRegistry
from amazon_photos_toolkit.core.services import (
    ConfirmationError,
    NotFoundError,
    RecycleBinService,
)

logger = logging.getLogger(__name__)
CORE_STATIC_DIR = Path(__file__).resolve().parent / "static"

_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'"
)


class CoreTrashRequest(BaseModel):
    node_ids: list[str] = Field(min_length=1, max_length=1000)
    module_id: str = Field(default="core", max_length=64)
    confirm: str = ""
    dry_run: bool = False


class CoreRestoreRequest(BaseModel):
    confirm: str = ""
    dry_run: bool = False


def create_app(
    data_dir: Path | str = ".",
    client_factory: Callable[[], MediaClient] | None = None,
    registry: ModuleRegistry | None = None,
) -> FastAPI:
    """Create the hardened modular FastAPI application mounting core services + registered modules."""
    if registry is None:
        from amazon_photos_toolkit.modules import build_default_registry

        registry = build_default_registry()

    paths = get_workspace_paths(data_dir)
    core_db = CoreStore(paths["db"])
    core_db.migrate_legacy_parquet(paths["parquet"], thumb_dir=paths["thumbs"])

    ctx = AppContext(paths=paths, core_db=core_db, client_factory=client_factory)
    recycle_service = RecycleBinService(ctx=ctx, registry=registry)
    session_token = secrets.token_urlsafe(32)

    for mod in registry.all():
        mod.init_db(core_db)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        for mod in registry.all():
            mod.on_startup(ctx)
        yield

    app = FastAPI(
        title="Amazon Photos Toolkit",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.ctx = ctx
    app.state.registry = registry
    app.state.recycle_service = recycle_service
    app.state.session_token = session_token

    # Reject non-localhost Host headers (blocks DNS rebinding)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def security_and_csrf_middleware(request: Request, call_next: Any) -> Any:
        if request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin and not origin.startswith(("http://127.0.0.1:", "http://localhost:")):
                return JSONResponse({"detail": "Forbidden origin."}, status_code=403)
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                provided = request.headers.get("x-toolkit-token", "")
                if not secrets.compare_digest(provided, session_token):
                    return JSONResponse(
                        {"detail": "Missing or invalid session token."},
                        status_code=403,
                    )

        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = _CSP_POLICY
        return response

    if CORE_STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(CORE_STATIC_DIR)), name="core-static")

    for mod in registry.all():
        router = mod.get_router(ctx)
        app.include_router(router, prefix=f"/api/modules/{mod.id}", tags=[mod.id])
        static_dir = mod.get_static_dir()
        if static_dir is not None and static_dir.exists():
            app.mount(
                f"/modules/{mod.id}/static",
                StaticFiles(directory=str(static_dir)),
                name=f"module-{mod.id}-static",
            )

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        index_path = CORE_STATIC_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=404, detail="Core UI assets not found")
        html = index_path.read_text(encoding="utf-8")
        token_meta = f'<meta name="toolkit-token" content="{session_token}" />'
        html = html.replace("</head>", f"  {token_meta}\n</head>", 1)
        return HTMLResponse(content=html)

    @app.get("/api/core/modules")
    def api_core_modules() -> dict[str, Any]:
        return {
            "version": __version__,
            "modules": [mod.to_metadata(ctx) for mod in registry.all()],
        }

    @app.get("/api/core/stats")
    def api_core_stats() -> dict[str, Any]:
        return core_db.compute_core_stats()

    @app.get("/api/core/thumb/{node_id}")
    async def api_core_thumbnail(
        node_id: str,
        width: int = Query(default=384),
    ) -> FileResponse:
        if width not in (384, 1200):
            raise HTTPException(status_code=422, detail="Supported thumbnail widths are 384 or 1200.")
        if not NODE_ID_RE.fullmatch(node_id):
            raise HTTPException(status_code=400, detail="Invalid node_id.")
        if core_db.get_media_node(node_id) is None:
            raise HTTPException(status_code=404, detail="Unknown media node.")

        thumbs_dir = paths["thumbs"].resolve()
        base_thumb = (thumbs_dir / f"{node_id}.jpg").resolve()
        if not base_thumb.is_relative_to(thumbs_dir):
            raise HTTPException(status_code=400, detail="Invalid path.")

        if width > 384:
            hd_dir = paths["thumbs_hd"].resolve()
            hd_path = (hd_dir / f"{node_id}_{width}.jpg").resolve()
            if not hd_path.is_relative_to(hd_dir):
                raise HTTPException(status_code=400, detail="Invalid path.")
            if hd_path.exists() and hd_path.stat().st_size > 0:
                return FileResponse(hd_path, media_type="image/jpeg")
            try:
                ap = ctx.get_client()
                downloaded = await ap.download_single_thumbnail(node_id, hd_path, width=width)
                if downloaded and downloaded.exists():
                    return FileResponse(downloaded, media_type="image/jpeg")
            except Exception as exc:
                logger.warning("HD thumbnail fallback to 384px for %s: %s", node_id, exc)

        if base_thumb.exists() and base_thumb.stat().st_size > 0:
            return FileResponse(base_thumb, media_type="image/jpeg")

        try:
            ap = ctx.get_client()
            downloaded = await ap.download_single_thumbnail(node_id, base_thumb, width=384)
            if downloaded and downloaded.exists():
                return FileResponse(downloaded, media_type="image/jpeg")
        except Exception as exc:
            logger.warning("Base thumbnail fetch failed for %s: %s", node_id, exc)

        raise HTTPException(status_code=404, detail="Thumbnail not available locally.")

    @app.post("/api/core/trash")
    def api_core_trash(payload: CoreTrashRequest) -> dict[str, Any]:
        try:
            result = recycle_service.trash(
                payload.node_ids,
                module_id=payload.module_id,
                confirm=payload.confirm,
                dry_run=payload.dry_run,
            )
            result.pop("responses", None)
            return result
        except (ValueError, ConfirmationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            logger.warning("Amazon Photos trash failed: %s", exc, exc_info=True)
            raise HTTPException(
                status_code=502,
                detail="Failed to move items to Amazon Photos Recycle Bin. Check logs and session cookies.",
            ) from exc

    @app.get("/api/core/audit")
    def api_core_audit() -> dict[str, Any]:
        return {"runs": core_db.list_audit_runs()}

    @app.post("/api/core/restore/{run_id}")
    def api_core_restore(run_id: str, payload: CoreRestoreRequest) -> dict[str, Any]:
        try:
            return recycle_service.restore(
                run_id,
                confirm=payload.confirm,
                dry_run=payload.dry_run,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConfirmationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            logger.warning("Amazon Photos restore failed for %s: %s", run_id, exc, exc_info=True)
            raise HTTPException(
                status_code=502,
                detail="Failed to restore batch from Amazon Photos Recycle Bin. Check logs and session cookies.",
            ) from exc

    return app
