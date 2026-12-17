"""Compatibility entry point for uvicorn main:app."""

from services.catalog.app import app

__all__ = ["app"]
