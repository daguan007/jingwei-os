"""v1 路由汇总。"""

from __future__ import annotations

from fastapi import APIRouter

from . import (
    auth, events, features, feedback, graph, health, llm, materials, persons, reports, review,
    roster, security, sync, users,
)

router = APIRouter(prefix="/api/v1")
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(features.router)
router.include_router(llm.router)
router.include_router(feedback.router)
router.include_router(materials.router)
router.include_router(reports.router)
router.include_router(security.router)
router.include_router(events.router)
router.include_router(persons.router)
router.include_router(roster.router)
router.include_router(graph.router)
router.include_router(review.router)
router.include_router(sync.router)
router.include_router(users.router)
