from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.db.connection import init_pool, close_pool
import logging

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info('Initializing DB connection pool...')
    init_pool()
    yield
    logger.info('Shutting down...')
    close_pool()
