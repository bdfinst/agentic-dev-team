from fastapi import FastAPI

from app.routes import invoices


def create_app() -> FastAPI:
    app = FastAPI(title="Invoice Service")
    app.include_router(invoices.router, prefix="/invoices")
    return app


app = create_app()
