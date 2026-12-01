"""Vercel ASGI adapter for the accepted API; no synthetic hosted identities."""
from pathlib import Path
import os
import sys

# Guard before importing main: development settings could load .env.local.
os.environ.setdefault("BRI_ENVIRONMENT", "hosted-development")
os.environ.setdefault("BRI_AUTH_MODE", "disabled")
if (
    os.environ["BRI_ENVIRONMENT"].strip().lower() != "hosted-development"
    or os.environ["BRI_AUTH_MODE"].strip().lower() not in {"disabled", "supabase"}
    or os.environ.get("BRI_DEV_AUTH_ENABLED", "").strip().lower() not in {"", "false"}
):
    raise RuntimeError("Vercel entrypoint requires hosted-development without synthetic authentication")

# Keep the existing src layout; requirements.txt remains the dependency manifest.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bri.api.main import app as app  # noqa: E402
