from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates


PRESENTATION_DIR = Path(__file__).resolve().parent
ASSETS_DIR = PRESENTATION_DIR / "assets"
templates = Jinja2Templates(directory=PRESENTATION_DIR / "templates")
router = APIRouter(include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
async def planner_page(request: Request) -> HTMLResponse:
    """여행 플래너 화면 렌더링."""
    return templates.TemplateResponse(request=request, name="planner.html")
