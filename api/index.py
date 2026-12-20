# Vercel entrypoint: exposes the FastAPI app as a Python serverless function.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.main import app  # noqa: E402,F401
