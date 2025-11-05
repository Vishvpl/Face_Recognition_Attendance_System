# config/settings.py
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Settings:
    # Runtime env: dev|prod|test
    ENV: str = os.getenv("ENV", "dev").lower()

    # Core
    DB_URL: str = os.getenv("DB_URL", "sqlite:///storage/fras.db")
    JWT_SECRET: str = os.getenv("JWT_SECRET", "dev_secret")
    JWT_EXPIRES_MIN: int = int(os.getenv("JWT_EXPIRES_MIN", "60"))

    # Server
    API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
    API_PORT: int = int(os.getenv("API_PORT", "8000"))

    # CV defaults
    CAMERA_INDEX: int = int(os.getenv("CAMERA_INDEX", "0"))

    # LBPH (if used)
    LBPH_THRESH: float = float(os.getenv("LBPH_THRESH", "85"))

    # Runtime behavior
    DEBOUNCE_SECONDS: int = int(os.getenv("DEBOUNCE_SECONDS", "120"))
    SINGLE_FACE_MODE: bool = os.getenv("SINGLE_FACE_MODE", "true").lower() == "true"

    # Dlib cosine-distance threshold (~0.6 common; lower is stricter)
    DLIB_THRESH: float = float(os.getenv("DLIB_THRESH", "0.6"))

settings = Settings()
