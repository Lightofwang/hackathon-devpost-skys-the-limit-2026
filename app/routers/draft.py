"""Draft Simulator Router."""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Body, HTTPException, Query, Response
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from app.services.draft import (
    advance_next_game,
    create_draft_session,
    delete_series,
    execute_action,
    get_draft_analysis,
    get_draft_state,
    get_series_list,
    get_series_history,
    rename_series,
    undo_last_action,
)
from app.services.recommend import get_recommendations

router = APIRouter()


class CreateDraftRequest(BaseModel):
    blue_team_id: str = Field(..., example="t01")
    red_team_id: str = Field(..., example="t02")
    series_type: str = Field("BO3", example="BO3")
    series_name: str = Field("", max_length=80, example="春季赛决赛")


class RenameSeriesRequest(BaseModel):
    series_name: str = Field(..., max_length=80, example="春季赛决赛")


class DraftActionRequest(BaseModel):
    champion_id: str = Field(..., example="c001")
    side: str = Field(..., example="blue")


class NextGameRequest(BaseModel):
    winner: Optional[str] = Field(None, example="blue")


@router.post("/draft")
def api_create_draft(payload: CreateDraftRequest):
    return create_draft_session(
        blue_team_id=payload.blue_team_id,
        red_team_id=payload.red_team_id,
        series_type=payload.series_type,
        series_name=payload.series_name,
    )


@router.get("/draft")
def api_list_drafts(
    status: Optional[str] = Query(None),
    team_id: Optional[str] = Query(None),
    series_type: Optional[str] = Query(None),
    query: Optional[str] = Query(None, max_length=80),
):
    if status and status not in ("in_progress", "completed"):
        raise HTTPException(status_code=400, detail="status must be in_progress or completed")
    if series_type and series_type not in ("BO1", "BO3", "BO5"):
        raise HTTPException(status_code=400, detail="series_type must be BO1, BO3, or BO5")
    return get_series_list(status=status, team_id=team_id, series_type=series_type, query=query)


@router.get("/draft/{draft_id}")
def api_get_draft(draft_id: str):
    return get_draft_state(draft_id)


@router.patch("/draft/{draft_id}")
def api_rename_draft(draft_id: str, payload: RenameSeriesRequest):
    return rename_series(draft_id, payload.series_name)


@router.delete("/draft/{draft_id}", status_code=204)
def api_delete_draft(draft_id: str):
    delete_series(draft_id)
    return Response(status_code=204)


@router.post("/draft/{draft_id}/ban")
def api_ban(draft_id: str, payload: DraftActionRequest):
    return execute_action(
        draft_id=draft_id,
        side=payload.side,
        action="ban",
        champion_id=payload.champion_id,
    )


@router.post("/draft/{draft_id}/pick")
def api_pick(draft_id: str, payload: DraftActionRequest):
    return execute_action(
        draft_id=draft_id,
        side=payload.side,
        action="pick",
        champion_id=payload.champion_id,
    )


@router.post("/draft/{draft_id}/undo")
def api_undo(draft_id: str):
    return undo_last_action(draft_id)


@router.get("/draft/{draft_id}/analysis")
def api_analysis(draft_id: str):
    return get_draft_analysis(draft_id)


@router.post("/draft/{draft_id}/recommend")
def api_recommend(
    draft_id: str,
    role: Optional[str] = Query(None),
    profile: Optional[str] = Query(None, description="Strategy profile: balanced, synergy, counter, comfort"),
    scarcity_guard: bool = Query(True, description="Enable Fearless self-choke ban guard, lethal pinch bans, and scarce-role pick priority"),
):
    return get_recommendations(draft_id, role_filter=role, profile=profile, scarcity_guard=scarcity_guard)


@router.post("/draft/{draft_id}/next-game")
def api_next_game(draft_id: str, payload: Optional[NextGameRequest] = Body(default=None)):
    winner = payload.winner if payload else None
    return advance_next_game(draft_id, winner=winner)


@router.get("/draft/{draft_id}/history")
def api_history(draft_id: str):
    return get_series_history(draft_id)


@router.get("/draft/{draft_id}/history/export")
def api_export_history(draft_id: str):
    history = get_series_history(draft_id)
    return JSONResponse(
        content=history,
        headers={"Content-Disposition": f'attachment; filename="draftlens-{draft_id}-history.json"'},
    )
