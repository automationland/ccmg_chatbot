"""Router serving the QA Management web dashboard (static HTML SPA)."""
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["Dashboard"])

HERE = Path(__file__).resolve().parent
HTML_PATH = HERE.parent / "templates" / "qa_dashboard.html"


@router.get("/admin/qa", include_in_schema=False, response_class=HTMLResponse)
async def qa_dashboard():
    """Serve the QA Record Management dashboard (SPA)."""
    return HTMLResponse(HTML_PATH.read_text(encoding="utf-8"))
