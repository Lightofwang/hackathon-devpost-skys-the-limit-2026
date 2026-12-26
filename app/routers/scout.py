"""Macro Scouting Router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from app.services.scout import generate_matchup_scout, generate_scout_report

router = APIRouter()


@router.get("/scout/matchup")
def get_matchup_scout_report(
    team_id: str = Query(..., description="Our team ID"),
    opponent_id: str = Query(..., description="Opponent team ID"),
    matches: int = Query(10, ge=1, le=50, description="Number of recent matches per team to analyze"),
):
    if team_id == opponent_id:
        raise HTTPException(status_code=400, detail="Our team and opponent must be different")
    report = generate_matchup_scout(team_id, opponent_id, matches_requested=matches)
    if report is None:
        raise HTTPException(status_code=404, detail="One or both teams not found")
    return report


@router.get("/scout/matchup/export")
def export_matchup_scout_report(
    team_id: str = Query(..., description="Our team ID"),
    opponent_id: str = Query(..., description="Opponent team ID"),
    matches: int = Query(10, ge=1, le=50, description="Number of recent matches per team to analyze"),
):
    if team_id == opponent_id:
        raise HTTPException(status_code=400, detail="Our team and opponent must be different")
    report = generate_matchup_scout(team_id, opponent_id, matches_requested=matches)
    if report is None:
        raise HTTPException(status_code=404, detail="One or both teams not found")
    return JSONResponse(
        content=report,
        headers={"Content-Disposition": f'attachment; filename="draftlens-matchup-{team_id}-vs-{opponent_id}.json"'},
    )


@router.get("/scout/{team_id}")
def get_scout_report(
    team_id: str,
    matches: int = Query(5, ge=1, le=50, description="Number of recent matches to analyze"),
):
    report = generate_scout_report(team_id, matches_requested=matches)
    if report is None:
        raise HTTPException(status_code=404, detail=f"Team '{team_id}' not found")
    return report


@router.get("/scout/{team_id}/export")
def export_scout_report(
    team_id: str,
    matches: int = Query(5, ge=1, le=50, description="Number of recent matches to analyze"),
):
    report = generate_scout_report(team_id, matches_requested=matches)
    if report is None:
        raise HTTPException(status_code=404, detail=f"Team '{team_id}' not found")
    return JSONResponse(
        content=report,
        headers={"Content-Disposition": f'attachment; filename="draftlens-scout-{team_id}.json"'},
    )
