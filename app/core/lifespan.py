"""Application lifecycle management — startup and shutdown events."""
from loguru import logger
from app.config.settings import get_settings


async def startup():
    """Handle application startup tasks."""
    settings = get_settings()
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")
    logger.info(f"Debug mode: {settings.debug}")
    logger.info(f"Qdrant URL: {settings.qdrant_url}")


async def shutdown():
    """Handle application shutdown tasks."""
    logger.info("Shutting down application")
