"""Application lifecycle management — startup and shutdown events."""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.config.settings import get_settings
from app.core.logger import logger


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown using FastAPI lifespan."""
    settings = get_settings()
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")
    logger.info(f"Debug mode: {settings.debug}")
    logger.info(f"Qdrant URL: {settings.qdrant_url}")
    yield
    logger.info("Shutting down application")
