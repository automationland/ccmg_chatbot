"""Main FastAPI application."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import chat, search, data_management, health, analyzer, qa_management, dashboard, land_price
from app.config.settings import get_settings
from app.core.lifespan import lifespan

settings = get_settings()
openapi_ui_url = f"{settings.root_path.rstrip('/')}/openapi.json" if settings.root_path else "/openapi.json"

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="RAG Chatbot API with FastAPI and Qdrant",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    root_path=settings.root_path,
    swagger_ui_parameters={"url": openapi_ui_url},
    lifespan=lifespan,
)

# Configure CORS — allowed_origins read from settings / environment variable
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router)
app.include_router(chat.router)
app.include_router(search.router)
app.include_router(data_management.router)
app.include_router(analyzer.router)
app.include_router(qa_management.router)
app.include_router(dashboard.router)
app.include_router(land_price.router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
