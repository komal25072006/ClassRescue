# ClassRescue

**ClassRescue** is a college timetable recovery web app. When a teacher takes sudden leave, a lab's computers go down, or a room is taken for an event, ClassRescue finds clash-free fixes, ranks three options, tracks substitute fairness, and generates short student notices in English, Hindi, Marathi, and WhatsApp format.

## Folder Structure

```text
ClassRescue/
├── app.py                 # FastAPI backend & static file server
├── engine.py              # Keyword parser, deterministic rules, fairness & 3-option solver
├── notices.py             # 3-line notice generator (English, Hindi, Marathi, WhatsApp)
├── data/
│   └── timetable.json     # Sample data: 3 classes, 6 teachers, 5 rooms (2 labs), 6 slots
├── static/
│   ├── index.html         # Single-page UI
│   ├── style.css          # Grid, yellow CHANGED cells, strikethrough, WhatsApp styling
│   └── app.js             # Frontend state, API calls, accept/reject, copy & undo
├── tests/
│   └── test_cases.py      # Automated tests: teacher leave, lab failure, room taken, multi-issue
└── requirements.txt       # Python dependencies
```

## Steps to Run

```powershell
cd C:\Users\manek\.gemini\antigravity\scratch\ClassRescue
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\uvicorn app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

## Run Tests

```powershell
.\.venv\Scripts\pytest -v tests\test_cases.py
```
