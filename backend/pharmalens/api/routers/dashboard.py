"""Saved dashboards: each signed-in user pins TRENDS views (a metric, breakdown, entities, period) to a page of their own."""
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ... import db
from ..common import cleanrows
from .watchlist import _who

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

DDL = """
CREATE SEQUENCE IF NOT EXISTS seq_dash;
CREATE TABLE IF NOT EXISTS dashboard_items (
    id BIGINT DEFAULT nextval('seq_dash') PRIMARY KEY, owner VARCHAR, title VARCHAR, params VARCHAR, created_at TIMESTAMP DEFAULT now())
"""
ALLOWED = {"metric", "scope", "keys", "period", "from", "to", "rollup", "chart"}


def ensure() -> None:
    with db.writer() as w:
        w.execute(DDL)


class Pin(BaseModel):
    title: str
    params: str      # the TRENDS query string


@router.get("")
def items(request: Request):
    try:
        who = _who(request)
    except HTTPException:
        return {"data": [], "signed_in": False}
    ensure()
    return {"data": cleanrows(db.rows(db.cursor(), "SELECT id, title, params, created_at FROM dashboard_items WHERE owner = ? ORDER BY id",
                                      [who])), "signed_in": True}


@router.post("")
def pin(p: Pin, request: Request):
    who = _who(request)
    clean = urlencode([(k, v) for k, v in parse_qsl(p.params.lstrip("?")) if k in ALLOWED])   # only TRENDS settings are kept
    if "metric=" not in clean:
        raise HTTPException(400, "a pin needs a metric")
    ensure()
    with db.writer() as w:
        if w.execute("SELECT count(*) FROM dashboard_items WHERE owner = ?", [who]).fetchone()[0] >= 40:
            raise HTTPException(400, "a dashboard holds 40 charts")
        new_id = w.execute("INSERT INTO dashboard_items (owner, title, params) VALUES (?, ?, ?) RETURNING id", [who, p.title[:200], clean]).fetchone()[0]
    return {"id": new_id}


@router.delete("/{item_id}")
def unpin(item_id: int, request: Request):
    who = _who(request)
    ensure()
    with db.writer() as w:
        w.execute("DELETE FROM dashboard_items WHERE id = ? AND owner = ?", [item_id, who])
    return {"removed": item_id}
