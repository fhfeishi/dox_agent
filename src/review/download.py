"""审查模块的带水印下载（设计 §6）。"""

from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import Response

from ..access.request import profile as profile_of
from ..access.request import store as access_store_of
from ..export import ExportJob, Kind, build


def stamped(path: Path, filename: str, request: Request, *, title: str = "") -> Response:
    """把一份本地文件变成带水印 PDF 再下发。"""
    current = access_store_of(request.app)
    profile = profile_of(request.app, request)
    if current is None or profile is None:
        raise HTTPException(503, "权限服务尚未就绪")
    job = ExportJob(kind=Kind.DOCUMENT, profile=profile, title=title or Path(filename).stem,
                    data=Path(path).read_bytes(), suffix=Path(path).suffix.lower(),
                    **current.watermark_options())
    result = build(job)
    return Response(result.data, media_type=result.media_type, headers=result.headers)
