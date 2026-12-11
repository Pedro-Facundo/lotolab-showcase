"""API read-only da LotoLab.

Nenhum endpoint deste módulo grava no SQLite ou dispara sincronização/modelos.
Operações mutáveis continuam exclusivas da CLI/service layer local.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import JSONResponse

from lotolab import __version__
from lotolab.crowd.dataset import crowd_dataset_summary
from lotolab.evaluation.gate_service import derive_scientific_gate
from lotolab.evaluation.power import planning_report
from lotolab.health import run_healthcheck
from lotolab.research.shadow_audit import audit, rows_from_db
from lotolab.reporting import (
    experiment_scoreboard,
    number_report,
    pair_report,
    shadow_scoreboard,
    status_report,
)
from lotolab.statistics.registry import registry_report
from lotolab.statistics.theory import expected_hits, hit_distribution, prize_range_probability


def create_app(
    db_path: str | Path | None = None,
    root_path: str | Path | None = None,
) -> FastAPI:
    database = Path(db_path or os.getenv("LOTOLAB_DB", "data/lotolab.db"))
    if root_path is not None:
        root = Path(root_path)
    elif os.getenv("LOTOLAB_ROOT"):
        root = Path(str(os.environ["LOTOLAB_ROOT"]))
    elif database.parent.name == "data":
        root = database.parent.parent
    else:
        root = Path(".")

    app = FastAPI(
        title="LotoLab API",
        version=__version__,
        description="API read-only do laboratório quantitativo LotoLab.",
    )
    app.state.db_path = database
    app.state.root_path = root

    @app.get("/api/v1/health")
    def health():
        report = run_healthcheck(database)
        payload = report.to_dict()
        if not report.ok:
            return JSONResponse(status_code=503, content=payload)
        return payload

    @app.get("/api/v1/status")
    def status():
        try:
            return status_report(database)
        except (FileNotFoundError, RuntimeError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/v1/theory")
    def theory():
        return {
            "game": "lotofacil",
            "pool": 25,
            "draw_size": 15,
            "simple_pick_size": 15,
            "expected_hits": expected_hits(),
            "hit_distribution": hit_distribution(),
            "p_11_plus": prize_range_probability(),
        }

    @app.get("/api/v1/theory/power")
    def power(
        comparisons: int = Query(default=1, ge=1, le=1000),
        alpha: float = Query(default=0.05, gt=0, lt=0.5),
        desired_power: float = Query(default=0.80, gt=0.5, lt=1),
    ):
        try:
            return planning_report(
                comparisons=comparisons,
                alpha=alpha,
                desired_power=desired_power,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/v1/features/registry")
    def features_registry(
        family: str | None = Query(default=None),
        status: str | None = Query(default=None),
        implementation_status: str | None = Query(default=None),
    ):
        try:
            return registry_report(
                family=family,
                status=status,
                implementation_status=implementation_status,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/v1/analysis/numbers")
    def numbers(window: int = Query(default=50, ge=1, le=5000)):
        try:
            return number_report(database, window=window)
        except (FileNotFoundError, RuntimeError, ValueError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/v1/analysis/pairs")
    def pairs(limit: int = Query(default=20, ge=1, le=300)):
        try:
            return pair_report(database, limit=limit)
        except (FileNotFoundError, RuntimeError, ValueError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/v1/shadow/scoreboard")
    def shadow():
        try:
            return {"models": shadow_scoreboard(database)}
        except (FileNotFoundError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/v1/shadow/audit")
    def shadow_audit(
        plan: str = Query(default="shadow-plan-v0.1", min_length=1, max_length=128),
        simulations: int = Query(default=1000, ge=1, le=2000),
    ):
        try:
            return audit(rows_from_db(database), plan=plan, simulations=simulations)
        except (FileNotFoundError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/v1/gate")
    def gate(plan_id: str | None = Query(default=None)):
        try:
            return derive_scientific_gate(database, plan_id=plan_id).to_dict()
        except (FileNotFoundError, RuntimeError, ValueError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/v1/experiments")
    def experiments(limit: int = Query(default=50, ge=1, le=500)):
        try:
            return experiment_scoreboard(database, limit=limit)
        except (FileNotFoundError, sqlite3.DatabaseError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/v1/crowd/summary")
    def crowd():
        try:
            return crowd_dataset_summary(database)
        except (FileNotFoundError, sqlite3.DatabaseError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return app


app = create_app()
