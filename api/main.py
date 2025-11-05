# api/main.py
from pathlib import Path
import os
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from api.auth import router as auth_router
from api.routers.subjects import router as subjects_router
from api.routers.students import router as students_router
from api.routers.attendance import router as attendance_router
from api.routers.training import router as training_router
from api.routers.reports import router as reports_router

# Use the fast, hardened web router when available; fall back to LBPH-only web
try:
    from api.routers.web_fast import router as web_router
except Exception as e:
    # Dlib-only policy: refuse to start without the fast dlib-based web router
    raise RuntimeError(f"Dlib-based web router required but unavailable: {e}")

from config.settings import settings
from scripts.db_bootstrap import ensure_database_ready

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Ensure database is ready before app initialization
logger.info("Initializing database...")
db_ready = ensure_database_ready(seed_demo=True)
if not db_ready:
    logger.error("Database initialization failed - app may not function correctly")

app = FastAPI(title="FRAS API")

# CORS middleware - allow all origins for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(subjects_router, prefix="/subjects", tags=["subjects"])
app.include_router(students_router, prefix="/students", tags=["students"])
app.include_router(attendance_router, prefix="/attendance", tags=["attendance"])
app.include_router(training_router, prefix="/training", tags=["training"])
app.include_router(reports_router, prefix="/reports", tags=["reports"])
app.include_router(web_router, prefix="/web", tags=["web"])

# ---- Security hardening: refuse default secret in non-dev ----
@app.on_event("startup")
def _startup_hardening():
    env = os.getenv("ENV", "dev").lower()
    if env != "dev" and settings.JWT_SECRET == "dev_secret":
        raise RuntimeError("Refusing to start: set a strong JWT_SECRET in production.")

# ---- Static app mount ----
def _resolve_static_dir() -> Path:
    candidates = [Path("gui"), Path("gui_web")]
    for c in candidates:
        if c.exists() and c.is_dir():
            return c
    return candidates[0]

_static_dir = _resolve_static_dir()
app.mount("/app", StaticFiles(directory=str(_static_dir), html=True), name="webapp")

@app.get("/healthz")
def healthz():
    return {"ok": True, "env": os.getenv("ENV", "dev"), "static_dir": str(_static_dir)}

@app.get("/")
def root():
    return RedirectResponse(url="/app/index.html")
