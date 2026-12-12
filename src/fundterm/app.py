from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from starlette.responses import JSONResponse

from fundterm import __version__
from fundterm.api.settings import router as settings_router
from fundterm.config import Config
from fundterm.llm.chatgpt.oauth import ChatGptOAuth
from fundterm.llm.chatgpt.tokens import TokenStore
from fundterm.llm.openrouter import OpenRouterOAuth, OpenRouterStore
from fundterm.providers.sec.client import SecError
from fundterm.security import LocalSecurity


def create_app(directory: Path | None = None, *, frontend: Path | None = None) -> FastAPI:
    if directory is None:
        from platformdirs import user_data_path

        directory = user_data_path("fundterm", appauthor=False)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if app.state.company_service is not None:
            await app.state.company_service.close()

    app = FastAPI(title="fundterm", version=__version__, lifespan=lifespan)
    app.state.directory = directory
    app.state.config = Config(directory)
    app.state.chatgpt_oauth = ChatGptOAuth(TokenStore(directory))
    app.state.openrouter_oauth = OpenRouterOAuth(OpenRouterStore(directory))
    app.state.company_service = None
    app.state.kpi_service = None
    app.add_middleware(LocalSecurity)
    app.include_router(settings_router)

    @app.exception_handler(SecError)
    async def sec_error(request: Request, error: SecError) -> JSONResponse:
        headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
        return JSONResponse({"detail": str(error)}, status_code=error.status, headers=headers)

    @app.get("/api/health")
    async def health() -> dict:
        return {"version": __version__, "status": "ok"}

    from fundterm.api.chart_templates import router as chart_templates_router
    from fundterm.api.charts import router as charts_router
    from fundterm.api.company import router as company_router
    from fundterm.api.kpi import router as kpi_router
    from fundterm.api.llm import auth_router as llm_auth_router
    from fundterm.api.llm import router as llm_router
    from fundterm.api.screener import router as screener_router
    from fundterm.api.watchlist import router as watchlist_router

    app.include_router(company_router)
    app.include_router(charts_router)
    app.include_router(chart_templates_router)
    app.include_router(kpi_router)
    app.include_router(llm_router)
    app.include_router(llm_auth_router)
    app.include_router(screener_router)
    app.include_router(watchlist_router)

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def unknown_api(path: str) -> None:
        raise HTTPException(404, "Unknown API route")

    dist = frontend or Path(str(files("fundterm").joinpath("web/dist")))
    if dist.is_dir():
        app.frontend("/", directory=dist, fallback="index.html")
    return app
