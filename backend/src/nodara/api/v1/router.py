"""Aggregator router for all /api/v1 endpoints."""

from fastapi import APIRouter

from nodara.api.v1 import health, investigations, network, wallets

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(network.router)
api_v1_router.include_router(wallets.router)
api_v1_router.include_router(investigations.router)
