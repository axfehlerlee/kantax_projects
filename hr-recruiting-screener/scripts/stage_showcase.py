"""Run from project root. Deploy the printed temporary directory to Vercel."""

import shutil
import tempfile
from pathlib import Path

out = Path(tempfile.mkdtemp(prefix="kant-public-"))
for name in (
    "api/screen.py",
    "index.html",
    "analytics.js",
    "app.js",
    "jobs.js",
    "style.css",
    "catalog.json",
    "opinions.json",
    "sample.b64",
    "kant.jpg",
    "build.mjs",
    "package.json",
    "requirements.txt",
    "vercel.json",
):
    target = out / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path("showcase") / name, target)
base = Path("src/hr_screener")
for name in (
    "__init__.py",
    "domain/*.py",
    "infrastructure/__init__.py",
    "infrastructure/graph/*.py",
    "application/__init__.py",
    "application/ports.py",
    "application/ingestion.py",
    "application/workflow_nodes.py",
):
    for file in base.glob(name):
        target = out / file.relative_to("src")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
print(out)
