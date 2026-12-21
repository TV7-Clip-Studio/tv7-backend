from fastapi import APIRouter, Depends

from app.deps.security import require_jwt_user

from . import (
    auth,
    campaigns,
    clips,
    cloud_ai,
    config,
    local_youtube_uploads,
    publish,
    social,
    uploads,
    users,
    videos,
    youtube,
)

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(
    users.router,
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_jwt_user)],
)
api_router.include_router(
    clips.router,
    prefix="/clips",
    tags=["clips"],
    dependencies=[Depends(require_jwt_user)],
)
api_router.include_router(
    videos.router,
    prefix="/videos",
    tags=["videos"],
)
api_router.include_router(
    publish.router,
    tags=["publish"],
    prefix="",
)
api_router.include_router(
    config.router,
    tags=["config"],
    prefix="/config",
)
api_router.include_router(
    uploads.router,
    tags=["uploads"],
    prefix="/uploads",
)
api_router.include_router(
    cloud_ai.router,
    tags=["cloud-ai"],
    prefix="/cloud-ai",
)
api_router.include_router(youtube.router, tags=["youtube"], prefix="/youtube")

api_router.include_router(social.router, tags=["social"], prefix="/social")

api_router.include_router(
    local_youtube_uploads.router, tags=["youtube-local-uploads"], prefix="/youtube/local-uploads"
)

api_router.include_router(campaigns.router, tags=["campaigns"], prefix="/campaigns")
