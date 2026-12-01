import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .db import sessionmaker_for
from .engine.auction import AuctionError
from .leagues import LEAGUES, LegacyLeaguePathMiddleware
from .models import AuctionSettings, AuctionState
from .routers import auction, auth, images, me, players, registrations, settings, teams, users
from .routers.deps import engine_for
from .security import GuardMiddleware
from .ws import endpoint as ws_endpoint

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if get_settings().jwt_secret.startswith("dev-secret"):
        logging.getLogger("cpl").warning("JWT_SECRET is the development default; set it in production")
    for key in LEAGUES:
        try:
            await engine_for(app, key).recover()
        except Exception:  # e.g. the league's schema hasn't been migrated yet
            logging.getLogger("cpl").exception("could not recover lot timers for league %s", key)
    yield
    for engine in getattr(app.state, "engines", {}).values():
        await engine.shutdown()


_docs = get_settings().api_docs  # interactive docs only when API_DOCS=true (local dev)
app = FastAPI(
    title="Codet Auctions",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if _docs else None,
)
app.add_middleware(GuardMiddleware)  # per-IP rate limit + body-size cap on /api
# Outermost: maps pre-league URLs (/api/players, /ws) to the cricket league (/api/cricket/players).
app.add_middleware(LegacyLeaguePathMiddleware)


@app.exception_handler(AuctionError)
async def auction_error_handler(_: Request, exc: AuctionError) -> JSONResponse:
    return JSONResponse({"detail": exc.message, "code": exc.code}, status_code=exc.status)


root = APIRouter(prefix="/api")


@root.get("/health")
async def health() -> dict:
    return {"ok": True}


@root.get("/leagues")
async def leagues() -> list[dict]:
    """Public: every league with its auction status, for the league picker page."""
    out = []
    for lg in LEAGUES.values():
        status, registration_open = "unavailable", False
        try:
            async with sessionmaker_for(lg)() as s:
                state = await s.get(AuctionState, 1)
                cfg = await s.get(AuctionSettings, 1)
                status = state.status if state else "unavailable"
                registration_open = bool(lg.registration and cfg and cfg.registration_open and status == "not_started")
        except Exception:  # schema not migrated yet
            logging.getLogger("cpl").warning("league %s is unavailable", lg.key, exc_info=True)
        out.append({"key": lg.key, "name": lg.name, "sport": lg.sport, "status": status,
                    "registration": lg.registration, "registration_open": registration_open})
    return out


# Every league route lives under /api/{league}/...; the league picks the schema, engine and logins.
api = APIRouter(prefix="/api/{league}")
for module in (auth, me, images, teams, players, settings, users, registrations, auction):
    api.include_router(module.router)

app.include_router(root)
app.include_router(api)
app.include_router(ws_endpoint.router)

# Serve the built React app (copied to ./static by the Dockerfile) with SPA fallback.
_static = Path(get_settings().static_dir)
if (_static / "index.html").exists():
    if (_static / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> Response:
        candidate = (_static / path).resolve()
        if path and candidate.is_file() and _static.resolve() in candidate.parents:
            return FileResponse(candidate)
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        return FileResponse(_static / "index.html", headers={"Cache-Control": "no-cache"})
