"""Aggregator router for all /api/v1 endpoints."""

from fastapi import APIRouter

from nodara.api.v1 import health

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
