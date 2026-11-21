from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class LocalSecurity:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers: dict[bytes, list[str]] = {}
        for key, value in scope["headers"]:
            headers.setdefault(key.lower(), []).append(value.decode("latin-1"))
        hosts = headers.get(b"host", [])
        error, status = "", 403
        if len(hosts) != 1:
            error = "Invalid Host"
        else:
            host = hosts[0]
            try:
                parsed = urlsplit(f"http://{host}")
                allowed = (
                    parsed.hostname in {"127.0.0.1", "localhost"}
                    and parsed.netloc == host
                    and parsed.username is None
                    and not parsed.path
                    and not parsed.query
                    and not parsed.fragment
                    and (parsed.port is None or 1 <= parsed.port <= 65535)
                )
            except ValueError:
                allowed = False
            if not allowed:
                error = "Invalid Host"
            origins = headers.get(b"origin", [])
            if origins and origins != [f"{scope['scheme']}://{host}"]:
                error = "Foreign Origin rejected"
            # Browsers send Sec-Fetch-Site on every request, including simple cross-site GETs
            # (for example <img src>) that carry no Origin header.
            fetch_sites = headers.get(b"sec-fetch-site", [])
            if scope["path"].startswith("/api/") and any(
                site not in {"same-origin", "none"} for site in fetch_sites
            ):
                error = "Cross-site request rejected"
        if not error and scope["method"] not in {"GET", "HEAD", "OPTIONS"}:
            content_types = headers.get(b"content-type", [])
            if (
                len(content_types) != 1
                or content_types[0].split(";", 1)[0].strip().lower() != "application/json"
            ):
                error, status = "JSON Content-Type required", 415
        if error:
            await JSONResponse({"detail": error}, status_code=status)(scope, receive, send)
            return
        await self.app(scope, receive, send)
