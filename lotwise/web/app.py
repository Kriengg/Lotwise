"""Lotwise homeowner web front end (FastAPI + server-rendered Jinja templates).

Run locally (Windows PowerShell, from the repo root):
    uvicorn lotwise.web.app:app --env-file lotwise/.env --port 8080 --reload
then open http://127.0.0.1:8080 . See README "Web front end".

Stateless by design: the form posts, the server builds the report and returns HTML. Nothing
the homeowner types is stored or logged by this app (uvicorn's access log shows only the
path). POST /report.pdf returns the branded PDF (lotwise/web/pdf.py) for the same answers.
Agents use /mcp/, /.well-known/agent-card.json and /a2a/* instead (lotwise/web/agent_api.py).
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from lotwise.config import data_dir, parcel_source
from lotwise.tools._data import read_csv
from lotwise.web import agent_api, narrative
from lotwise.web.pdf import render_pdf, report_id
from lotwise.web.report import ReportRequest, build_report

HERE = Path(__file__).resolve().parent

INT_FIELDS = {"existing_units"}
FLOAT_FIELDS = {
    "lot_area_m2", "lot_width_m", "principal_gfa_m2", "principal_ground_floor_m2",
    "existing_coverage_m2", "rear_yard_depth_m", "min_side_yard_m", "path_to_suite_entrance_m",
    "basement_ceiling_height_m", "basement_clear_under_beams_m", "egress_window_area_m2",
    "egress_window_min_dimension_m", "planned_gfa_m2",
}
BOOL_FIELDS = {"has_lane", "municipal_water_sewer", "owner_occupied"}
CHOICES = {
    "dwelling_type": {"single_detached", "semi_detached", "townhouse", "duplex", "triplex"},
    "suite_location": {"basement", "above_grade"},
    "bedrooms": {"studio", "1", "2", "3"},
}
MAX_ADDRESS_LEN = 120
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")


def test_mode() -> bool:
    """True everywhere except a PROD deployment (LOTWISE_ENV=prod)."""
    return os.getenv("LOTWISE_ENV", "local").lower() != "prod"


def synthetic_addresses() -> list[str]:
    if parcel_source() != "synthetic":
        return []
    return [r["address"] for r in read_csv("synthetic", "parcels.csv")]


def parse_form(form: dict[str, Any]) -> tuple[ReportRequest, dict[str, str]]:
    """Form strings -> ReportRequest. Blank means "not stated". Returns (request, errors)."""
    values: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for name in ReportRequest.field_names():
        raw = str(form.get(name, "") or "").strip()
        if raw == "":
            continue
        try:
            if name == "address":
                if len(raw) > MAX_ADDRESS_LEN:
                    raise ValueError(f"Keep the address under {MAX_ADDRESS_LEN} characters.")
                values[name] = raw
            elif name in INT_FIELDS:
                n = int(raw)
                if not 1 <= n <= 10:
                    raise ValueError("Enter a whole number from 1 to 10.")
                values[name] = n
            elif name in FLOAT_FIELDS:
                x = float(raw)
                if not 0 <= x <= 100000:
                    raise ValueError("Enter a positive number.")
                values[name] = x
            elif name in BOOL_FIELDS:
                if raw not in ("yes", "no"):
                    raise ValueError("Choose yes or no.")
                values[name] = raw == "yes"
            elif name in CHOICES:
                if raw not in CHOICES[name]:
                    raise ValueError("Choose one of the listed options.")
                values[name] = raw
        except ValueError as err:
            msg = str(err)
            errors[name] = msg if not msg.startswith(("invalid literal", "could not convert")) \
                else "Enter a number, for example 12.5."
    if "address" not in values and "address" not in errors:
        errors["address"] = "Enter a street address in Hamilton."
    return ReportRequest(**values), errors


def form_values(req: ReportRequest, raw: Optional[dict[str, Any]] = None) -> dict[str, str]:
    """Values to put back in the form: what was typed, so nothing is lost on an error."""
    if raw is not None:
        return {k: str(raw.get(k, "") or "") for k in ReportRequest.field_names()}
    out = {}
    for k, v in req.stated().items():
        out[k] = "yes" if v is True else "no" if v is False else (f"{v:g}" if isinstance(v, float) else str(v))
    return out


def cad(value: Any) -> str:
    try:
        return f"${float(value):,.0f}"
    except (TypeError, ValueError):
        return "n/a"


def num(value: Any) -> str:
    if value is None:
        return "not given"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value).replace("_", " ")


def create_app() -> FastAPI:
    mcp_server = agent_api.build_mcp_server()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with agent_api.mcp_lifespan(mcp_server):
            yield

    app = FastAPI(title="Lotwise", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.filters["cad"] = cad
    templates.env.filters["num"] = num

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        if request.scope["path"] == "/mcp":  # serve /mcp and /mcp/ alike, no 307 for clients
            request.scope["path"] = "/mcp/"
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path not in ("/health", "/healthz") and not request.url.path.startswith("/static"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def page(request: Request, name: str, status: int = 200, **ctx: Any) -> HTMLResponse:
        ctx.update({
            "test_mode": test_mode(),
            "parcel_source": parcel_source(),
            "narrative_enabled": narrative.enabled(),
        })
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    def form_page(request: Request, values: dict, errors: dict, status: int = 200,
                  lookup: Optional[dict] = None) -> HTMLResponse:
        return page(request, "form.html", status, values=values, errors=errors, lookup=lookup,
                    synthetic=synthetic_addresses())

    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request) -> HTMLResponse:
        return form_page(request, {}, {})

    @app.post("/edit", response_class=HTMLResponse)
    async def edit(request: Request) -> HTMLResponse:
        raw = dict(await request.form())
        return form_page(request, form_values(ReportRequest(), raw), {})

    @app.post("/report", response_class=HTMLResponse)
    async def make_report(request: Request) -> HTMLResponse:
        raw = dict(await request.form())
        req, errors = parse_form(raw)
        if errors:
            return form_page(request, form_values(req, raw), errors, status=422)
        result = build_report(req)
        if result["status"] != "ok":
            return form_page(request, form_values(req, raw), {}, status=422, lookup=result)
        summary = None
        if raw.get("ai_summary") == "yes" and narrative.enabled():
            summary = await narrative.summarize(req)
        return page(request, "report.html", r=result, summary=summary, values=form_values(req))

    @app.post("/report.pdf")
    async def report_pdf(request: Request) -> Response:
        """Same answers as /report, returned as the branded PDF (no AI summary: the paid
        report stays deterministic)."""
        raw = dict(await request.form())
        req, errors = parse_form(raw)
        if errors:
            return form_page(request, form_values(req, raw), errors, status=422)
        result = build_report(req)
        if result["status"] != "ok":
            return form_page(request, form_values(req, raw), {}, status=422, lookup=result)
        pdf = render_pdf(result, test_mode=test_mode())
        return Response(pdf, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="lotwise-report-{report_id(result)}.pdf"',
        })

    @app.get("/llms.txt", response_class=PlainTextResponse)
    async def llms_txt() -> str:
        return agent_api.llms_txt()

    # /health: Cloud Run's Google front end reserves paths ending in "z" (it answers /healthz
    # itself with a 404), so public checks use /health. /healthz stays for local tools.
    @app.get("/health", response_class=PlainTextResponse)
    @app.get("/healthz", response_class=PlainTextResponse, include_in_schema=False)
    async def healthz() -> str:
        return "ok" if (data_dir() / "hamilton" / "adu_rules.csv").exists() else "missing data"

    # Agent-facing doors (see agent_api.py): A2A card + bindings, and MCP at /mcp/.
    agent_api.add_a2a_routes(app)
    app.mount("/mcp", agent_api.mcp_asgi_app(mcp_server))
    return app


app = create_app()
