from fastapi import APIRouter, Request

from fundterm.config import Identity

router = APIRouter(prefix="/api/settings")


@router.get("")
async def settings(request: Request) -> dict:
    identity = request.app.state.config.read()
    return {"configured": identity is not None, **(identity.model_dump() if identity else {})}


@router.post("")
async def save_settings(identity: Identity, request: Request) -> dict:
    request.app.state.config.save(identity)
    return {"configured": True}
