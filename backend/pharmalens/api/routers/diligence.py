"""Supplier due diligence (pharmalens/diligence.py)."""
from fastapi import APIRouter, HTTPException

from ... import db
from ...diligence import check
from ..common import cleanrows, csv_response

router = APIRouter(tags=["diligence"])


@router.get("/diligence")
def diligence(maker: str, format: str | None = None):
    out = check(db.cursor(), maker)
    if not out:
        raise HTTPException(404, "unknown manufacturer")
    if format in ("csv", "xlsx"):      # the owner's export (api/main.py)
        rows = [{"Area": c["area"], "Result": c["level"], "Finding": c["finding"], "Evidence": c["evidence"]} for c in out["checks"]]
        name = "due-diligence-" + "".join(ch if ch.isalnum() else "-" for ch in out["maker"]["name"].lower())[:50]
        return csv_response(rows, name, format, ["reg_nsq", "firm_debarments", "fda_inspections", "fda_compliance_actions", "usfda_actions"])
    out["maker"] = cleanrows([out["maker"]])[0]
    return out
