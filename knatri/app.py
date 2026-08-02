"""
knatri - منصة استضافة تشغيل ملفات Python و ZIP
-------------------------------------------------
ميزات:
- رفع وتشغيل ملفات Python (.py)
- رفع وتشغيل ملفات ZIP (فك الضغط وتشغيل الملف الرئيسي)
- عرض وتصفح محتويات الملفات
- إظهار الأخطاء (stdout / stderr)
- تشغيل عدة ملفات في نفس الوقت (عزل كل ملف في workspace مستقل)
"""

import os
import sys
import uuid
import json
import shutil
import zipfile
import asyncio
import traceback
import mimetypes
from pathlib import Path
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    FileResponse,
    PlainTextResponse,
    RedirectResponse,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

# ====================================================================
# الإعدادات الأساسية
# ====================================================================
BASE_DIR = Path(__file__).resolve().parent
UPLOADS_DIR = BASE_DIR / "uploads"
WORKSPACES_DIR = BASE_DIR / "workspaces"
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
WORKSPACES_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="knatri - استضافة Python و ZIP")

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# سجل عمليات التشغيل (في الذاكرة)
RUN_LOGS: dict[str, dict] = {}

# الحد الأقصى لحجم الملف (50 ميجابايت)
MAX_FILE_SIZE = 50 * 1024 * 1024

PYTHON_BIN = sys.executable


# ====================================================================
# دوال مساعدة
# ====================================================================
def safe_join(base: Path, *paths: str) -> Path:
    """ينضم المسارات بأمان لمنع الخروج خارج المجلد الأساسي."""
    base = base.resolve()
    target = (base.joinpath(*paths)).resolve()
    if not str(target).startswith(str(base)):
        raise HTTPException(status_code=400, detail="مسار غير صالح")
    return target


def detect_main_file(workspace: Path) -> Optional[Path]:
    """يكتشف الملف الرئيسي للتشغيل داخل workspace."""
    candidates = []

    # 1) ملفات python على المستوى الجذري
    py_files = sorted(workspace.glob("*.py"))
    for f in py_files:
        name = f.name.lower()
        if name in ("main.py", "app.py", "run.py", "start.py", "server.py"):
            return f
        if name not in ("setup.py", "test.py", "tests.py", "__init__.py", "conftest.py"):
            candidates.append(f)

    if candidates:
        # إذا كان هناك ملف واحد فقط، نشغّله
        root_py = [f for f in py_files if f.parent == workspace]
        if len(root_py) == 1:
            return root_py[0]
        # نختر الأقصر اسمًا / أو main
        for pref in ("main.py", "app.py", "run.py", "start.py"):
            for c in candidates:
                if c.name.lower() == pref:
                    return c
        return candidates[0]

    # 2) ابحث في المجلدات الفرعية
    for f in sorted(workspace.rglob("*.py")):
        name = f.name.lower()
        if name in ("main.py", "app.py", "run.py", "start.py", "server.py"):
            return f
        candidates.append(f)

    return candidates[0] if candidates else None


def detect_requirements(workspace: Path) -> Optional[Path]:
    """يبحث عن ملف requirements.txt."""
    for name in ("requirements.txt", "requirements-dev.txt"):
        p = workspace / name
        if p.exists():
            return p
        # ابحث في المجلدات الفرعية
        for p in workspace.rglob(name):
            return p
    return None


def install_requirements(workspace: Path) -> tuple[bool, str]:
    """يثبّت المتطلبات إن وُجدت."""
    req = detect_requirements(workspace)
    if not req:
        return True, "لا يوجد ملف requirements.txt"
    # نثبّت بشكل متزامن (سرعة)
    import subprocess
    result = subprocess.run(
        [PYTHON_BIN, "-m", "pip", "install", "-r", str(req), "--quiet"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    out = (result.stdout or "") + (result.stderr or "")
    if result.returncode == 0:
        return True, out[-2000:] if out else "تم تثبيت المتطلبات بنجاح"
    return False, out[-3000:] if out else "فشل تثبيت المتطلبات"


async def run_python_file(workspace: Path, main_file: Path, timeout: int = 60) -> dict:
    """يشغّل ملف Python داخل workspace مع التقاط الإخراج والأخطاء."""
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    # اجعل workspace في مسار البحث
    env["PYTHONPATH"] = str(workspace) + os.pathsep + env.get("PYTHONPATH", "")

    started = datetime.now().isoformat(timespec="seconds")
    try:
        proc = await asyncio.create_subprocess_exec(
            PYTHON_BIN, "-u", str(main_file),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(workspace),
            env=env,
        )
    except Exception as e:
        return {
            "success": False,
            "stdout": "",
            "stderr": f"تعذّر بدء العملية: {e}",
            "exit_code": -1,
            "started": started,
            "finished": datetime.now().isoformat(timespec="seconds"),
        }

    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        stdout = stdout_b.decode("utf-8", errors="replace")
        stderr = stderr_b.decode("utf-8", errors="replace")
        exit_code = proc.returncode
        finished = datetime.now().isoformat(timespec="seconds")
        return {
            "success": exit_code == 0,
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": exit_code,
            "started": started,
            "finished": finished,
            "timed_out": False,
        }
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return {
            "success": False,
            "stdout": "",
            "stderr": f"انتهت المهلة الزمنية ({timeout} ثانية). قد يكون البرنامج يعمل في حلقة لا نهائية أو خادمًا طويلاً.",
            "exit_code": -1,
            "started": started,
            "finished": datetime.now().isoformat(timespec="seconds"),
            "timed_out": True,
        }


def read_text_file(path: Path, limit: int = 200000) -> str:
    """يقرأ ملفًا نصيًا مع حد للحجم."""
    try:
        data = path.read_bytes()
        text = data.decode("utf-8", errors="replace")
        if len(text) > limit:
            text = text[:limit] + f"\n\n... [تم اقتطاع المحتوى، الحجم الكلي {len(data)} بايت] ..."
        return text
    except Exception as e:
        return f"تعذّر قراءة الملف: {e}"


def build_tree(workspace: Path) -> list:
    """يبني شجرة ملفات workspace للعرض."""
    tree = []

    def add_dir(path: Path, rel: str):
        items = []
        for child in sorted(path.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
            if child.name.startswith(".") or child.name == "__pycache__":
                continue
            child_rel = str(child.relative_to(workspace))
            if child.is_dir():
                items.append({
                    "name": child.name,
                    "path": child_rel,
                    "type": "dir",
                    "children": add_dir(child, child_rel),
                })
            else:
                size = child.stat().st_size
                items.append({
                    "name": child.name,
                    "path": child_rel,
                    "type": "file",
                    "size": size,
                    "ext": child.suffix.lower(),
                })
        return items

    return add_dir(workspace, "")


def workspace_info(ws_id: str) -> dict:
    ws = WORKSPACES_DIR / ws_id
    if not ws.exists():
        return None
    meta_path = ws / ".knatri_meta.json"
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text("utf-8"))
        except Exception:
            pass
    main = detect_main_file(ws)
    return {
        "id": ws_id,
        "name": meta.get("name", ws_id),
        "original_filename": meta.get("original_filename", ""),
        "type": meta.get("type", "unknown"),
        "created": meta.get("created", ""),
        "main_file": str(main.relative_to(ws)) if main else None,
        "has_requirements": detect_requirements(ws) is not None,
    }


def list_workspaces() -> list:
    if not WORKSPACES_DIR.exists():
        return []
    result = []
    for d in sorted(WORKSPACES_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if d.is_dir():
            info = workspace_info(d.name)
            if info:
                result.append(info)
    return result


# ====================================================================
# المسارات (Routes)
# ====================================================================
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "workspaces": list_workspaces(),
        },
    )


@app.get("/api/workspaces")
async def api_list_workspaces():
    return JSONResponse({"workspaces": list_workspaces()})


@app.post("/api/upload")
async def api_upload(file: UploadFile = File(...)):
    """يرفع ملف Python أو ZIP وينشئ workspace له."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="لم يتم إرسال ملف")

    filename = file.filename
    ext = Path(filename).suffix.lower()

    if ext not in (".py", ".zip"):
        raise HTTPException(
            status_code=400,
            detail="نوع الملف غير مدعوم. الرجاء رفع ملف .py أو .zip",
        )

    # اقرأ المحتوى مع فحص الحجم
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="حجم الملف يتجاوز الحد المسموح (50 ميجابايت)")

    ws_id = uuid.uuid4().hex[:12]
    ws = WORKSPACES_DIR / ws_id
    ws.mkdir(parents=True, exist_ok=True)

    meta = {
        "name": Path(filename).stem,
        "original_filename": filename,
        "type": "python" if ext == ".py" else "zip",
        "created": datetime.now().isoformat(timespec="seconds"),
    }

    if ext == ".py":
        (ws / filename).write_bytes(content)
        meta["main_file"] = filename
    else:
        # فك ضغط ZIP
        try:
            import io
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                # فحص أمني لمنع path traversal
                for member in zf.namelist():
                    if member.startswith("/") or ".." in Path(member).parts:
                        raise HTTPException(status_code=400, detail=f"مسار غير آمن في الأرشيف: {member}")
                zf.extractall(ws)
        except zipfile.BadZipFile:
            shutil.rmtree(ws, ignore_errors=True)
            raise HTTPException(status_code=400, detail="ملف ZIP تالف أو غير صالح")
        except HTTPException:
            shutil.rmtree(ws, ignore_errors=True)
            raise
        except Exception as e:
            shutil.rmtree(ws, ignore_errors=True)
            raise HTTPException(status_code=400, detail=f"خطأ في فك الضغط: {e}")

        main = detect_main_file(ws)
        if main:
            meta["main_file"] = str(main.relative_to(ws))
        else:
            meta["main_file"] = None

    (ws / ".knatri_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")

    return JSONResponse({
        "success": True,
        "workspace_id": ws_id,
        "workspace": workspace_info(ws_id),
        "message": "تم رفع الملف بنجاح",
    })


@app.get("/workspace/{ws_id}")
async def view_workspace(request: Request, ws_id: str):
    ws = WORKSPACES_DIR / ws_id
    if not ws.exists():
        raise HTTPException(status_code=404, detail="مساحة العمل غير موجودة")
    info = workspace_info(ws_id)
    tree = build_tree(ws)
    return templates.TemplateResponse(
        request,
        "workspace.html",
        {
            "info": info,
            "tree": tree,
        },
    )


@app.get("/api/workspace/{ws_id}/tree")
async def api_tree(ws_id: str):
    ws = WORKSPACES_DIR / ws_id
    if not ws.exists():
        raise HTTPException(status_code=404, detail="مساحة العمل غير موجودة")
    return JSONResponse({
        "id": ws_id,
        "tree": build_tree(ws),
        "info": workspace_info(ws_id),
    })


@app.get("/api/workspace/{ws_id}/file")
async def api_read_file(ws_id: str, path: str = ""):
    ws = WORKSPACES_DIR / ws_id
    if not ws.exists():
        raise HTTPException(status_code=404, detail="مساحة العمل غير موجودة")
    target = safe_join(ws, path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="الملف غير موجود")
    ext = target.suffix.lower()
    # أنواع نصية
    text_exts = {
        ".py", ".txt", ".md", ".json", ".yml", ".yaml", ".toml", ".cfg", ".ini",
        ".csv", ".html", ".css", ".js", ".ts", ".xml", ".log", ".sh", ".env",
        ".rst", ".sql", ".c", ".cpp", ".h", ".java", ".rb", ".go", ".rs", ".php",
    }
    if ext in text_exts or mimetypes.guess_type(str(target))[0] and mimetypes.guess_type(str(target))[0].startswith("text"):
        content = read_text_file(target)
        return JSONResponse({
            "path": path,
            "name": target.name,
            "size": target.stat().st_size,
            "ext": ext,
            "is_text": True,
            "content": content,
        })
    else:
        return JSONResponse({
            "path": path,
            "name": target.name,
            "size": target.stat().st_size,
            "ext": ext,
            "is_text": False,
            "content": None,
            "message": "ملف ثنائي - يمكن تحميله فقط",
        })


@app.get("/api/workspace/{ws_id}/download")
async def api_download_file(ws_id: str, path: str = ""):
    ws = WORKSPACES_DIR / ws_id
    if not ws.exists():
        raise HTTPException(status_code=404, detail="مساحة العمل غير موجودة")
    target = safe_join(ws, path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="الملف غير موجود")
    return FileResponse(str(target), filename=target.name)


@app.post("/api/workspace/{ws_id}/run")
async def api_run(ws_id: str, path: Optional[str] = None, install: bool = True, timeout: int = 60):
    """يشغّل ملف Python (الرئيسي أو المحدد) في workspace."""
    ws = WORKSPACES_DIR / ws_id
    if not ws.exists():
        raise HTTPException(status_code=404, detail="مساحة العمل غير موجودة")

    if path:
        main_file = safe_join(ws, path)
        if not main_file.exists() or not main_file.is_file():
            raise HTTPException(status_code=404, detail="الملف المحدد غير موجود")
    else:
        main_file = detect_main_file(ws)
        if not main_file:
            raise HTTPException(status_code=400, detail="لم يتم العثور على ملف Python قابل للتشغيل")

    if not main_file.suffix.lower() == ".py":
        raise HTTPException(status_code=400, detail="الملف ليس ملف Python")

    # تثبيت المتطلبات (اختياري)
    install_log = ""
    if install:
        ok, install_log = install_requirements(ws)
        if not ok:
            return JSONResponse({
                "success": False,
                "stdout": "",
                "stderr": f"فشل تثبيت المتطلبات:\n{install_log}",
                "exit_code": -1,
                "install_log": install_log,
                "main_file": str(main_file.relative_to(ws)),
            })

    # التشغيل
    result = await run_python_file(ws, main_file, timeout=timeout)
    result["main_file"] = str(main_file.relative_to(ws))
    result["workspace_id"] = ws_id
    if install_log:
        result["install_log"] = install_log

    # سجّل النتيجة
    RUN_LOGS[ws_id] = result

    return JSONResponse(result)


@app.delete("/api/workspace/{ws_id}")
async def api_delete_workspace(ws_id: str):
    ws = WORKSPACES_DIR / ws_id
    if not ws.exists():
        raise HTTPException(status_code=404, detail="مساحة العمل غير موجودة")
    shutil.rmtree(ws, ignore_errors=True)
    RUN_LOGS.pop(ws_id, None)
    return JSONResponse({"success": True, "message": "تم حذف مساحة العمل"})


@app.get("/health")
async def health():
    return {"status": "ok", "service": "knatri"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=int(os.environ.get("KNATRI_PORT", "8000")),
        reload=False,
    )
