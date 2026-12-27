import copy
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from engine import apply_changes, generate_options, load_timetable_data
from notices import generate_notices

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="ClassRescue", description="College Timetable Rescue Assistant")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class AnalyzeRequest(BaseModel):
    message: str


class ApplyRequest(BaseModel):
    changes: List[Dict[str, Any]]
    label: str = "Applied timetable update"


def _init_state() -> Dict[str, Any]:
    initial_data = load_timetable_data()
    return {
        "current": copy.deepcopy(initial_data),
        "history": [
            {
                "step": 0,
                "label": "Initial Timetable",
                "timestamp": datetime.now().strftime("%H:%M:%S"),
                "state": copy.deepcopy(initial_data),
                "notices": generate_notices([]),
            }
        ],
    }


STATE = _init_state()


def _public_history() -> List[Dict[str, Any]]:
    return [
        {"step": h["step"], "label": h["label"], "timestamp": h["timestamp"]}
        for h in STATE["history"]
    ]


@app.get("/")
def serve_home():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/timetable")
def get_timetable():
    latest = STATE["history"][-1]
    return {
        "data": STATE["current"],
        "history": _public_history(),
        "notices": latest["notices"],
    }


@app.post("/api/analyze")
def analyze_issue(req: AnalyzeRequest):
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Please enter an issue message.")
    return generate_options(req.message, STATE["current"])


@app.post("/api/apply")
def apply_plan(req: ApplyRequest):
    if not req.changes:
        raise HTTPException(status_code=400, detail="No changes selected to apply.")

    updated = apply_changes(STATE["current"], req.changes)
    notices = generate_notices(req.changes)
    step_num = len(STATE["history"])

    STATE["current"] = updated
    STATE["history"].append(
        {
            "step": step_num,
            "label": req.label,
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "state": copy.deepcopy(updated),
            "notices": notices,
        }
    )

    return {
        "data": STATE["current"],
        "history": _public_history(),
        "notices": notices,
    }


@app.post("/api/undo/{step}")
def undo_to_step(step: int):
    if step < 0 or step >= len(STATE["history"]):
        raise HTTPException(status_code=404, detail="Step not found in undo timeline.")

    STATE["history"] = STATE["history"][: step + 1]
    target = STATE["history"][-1]
    STATE["current"] = copy.deepcopy(target["state"])

    return {
        "data": STATE["current"],
        "history": _public_history(),
        "notices": target["notices"],
    }


@app.post("/api/reset")
def reset_timetable():
    global STATE
    STATE = _init_state()
    return {
        "data": STATE["current"],
        "history": _public_history(),
        "notices": STATE["history"][0]["notices"],
    }
