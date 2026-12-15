"""Run from project root. Deploy the printed temporary directory to Vercel."""

import shutil
import tempfile
from pathlib import Path

out = Path(tempfile.mkdtemp(prefix="kant-public-"))
for name in (
    "api/screen.py",
    "api/live.py",
    "practice.js",
    "opinions.json",
    "index.html",
    "analytics.js",
    "app.js",
    "jobs.js",
    "resume.js",
    "style.css",
    "catalog.json",
    "sample.b64",
    "kant.jpg",
    "build.mjs",
    "package.json",
    "requirements.txt",
    "vercel.json",
):
    # Preserve the original public contract for previously cached clients.
    target = out / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path("showcase") / name, target)
# Only the graph and its pure dependencies. No worker, CLI, secrets or HR routes.
for name in (
    "__init__", "infrastructure/__init__", "infrastructure/graph/__init__",
    "infrastructure/graph/document_subgraph", "infrastructure/graph/peer_review_subgraph",
    "infrastructure/graph/workflow", "application/__init__", "application/ports",
    "application/ingestion", "application/workflow_nodes", "domain/__init__",
    "domain/evidence", "domain/resume", "domain/briefing", "domain/state", "domain/drafting",
    "domain/review", "domain/rubric", "domain/salary", "domain/card",
):
    file = Path("hr_screener") / (name + ".py")
    (out / file).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path("src") / file, out / file)
print(out)
