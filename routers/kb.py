# 知识库管理接口：增删改查
import uuid
import shutil
import time
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException

from config import BASE_DIR, CHROMA_BASE_DIR, ops_logger
from models import CreateKBRequest, RenameKBRequest
from storage import (
    load_kb_index, save_kb_index,
    get_kb_storage_dir, get_kb_chroma_dir,
    kb_storage
)

router = APIRouter()


@router.post("/api/kb")
async def create_kb(request: CreateKBRequest):
    kb_id = str(uuid.uuid4())
    now = datetime.now().isoformat()
    kb_index = load_kb_index()
    kb_index["knowledge_bases"][kb_id] = {
        "name": request.name.strip() or "未命名知识库",
        "created_at": now,
        "updated_at": now
    }
    save_kb_index(kb_index)
    get_kb_storage_dir(kb_id)
    get_kb_chroma_dir(kb_id)
    ops_logger.info(f"Created KB: {kb_id} - {request.name}")
    return {"success": True, "kb_id": kb_id,
            "name": kb_index["knowledge_bases"][kb_id]["name"], "created_at": now}


@router.get("/api/kb")
async def list_kb():
    kb_index = load_kb_index()
    result = []
    for kb_id, info in kb_index["knowledge_bases"].items():
        stats = kb_storage.get_stats(kb_id)
        docs = kb_storage.get_all_documents(kb_id)
        result.append({
            "kb_id": kb_id,
            "name": info["name"],
            "created_at": info["created_at"],
            "updated_at": info.get("updated_at", info["created_at"]),
            "total_documents": len(docs),
            "total_chunks": stats["total_chunks"],
            "total_vectors": stats["total_vectors"]
        })
    result.sort(key=lambda x: x["updated_at"], reverse=True)
    return {"success": True, "knowledge_bases": result}


@router.patch("/api/kb/{kb_id}")
async def rename_kb(kb_id: str, request: RenameKBRequest):
    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")
    kb_index["knowledge_bases"][kb_id]["name"] = request.name.strip()
    kb_index["knowledge_bases"][kb_id]["updated_at"] = datetime.now().isoformat()
    save_kb_index(kb_index)
    return {"success": True, "kb_id": kb_id, "name": request.name}


@router.delete("/api/kb/{kb_id}")
async def delete_kb(kb_id: str):
    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")
    kb_name = kb_index["knowledge_bases"][kb_id]["name"]
    del kb_index["knowledge_bases"][kb_id]
    save_kb_index(kb_index)
    storage_dir = BASE_DIR / kb_id
    if storage_dir.exists():
        shutil.rmtree(storage_dir, ignore_errors=True)
    chroma_dir = Path(CHROMA_BASE_DIR) / kb_id
    if chroma_dir.exists():
        for _ in range(5):
            try:
                shutil.rmtree(chroma_dir)
                break
            except PermissionError:
                time.sleep(0.3)
        else:
            shutil.rmtree(chroma_dir, ignore_errors=True)
    ops_logger.info(f"Deleted KB: {kb_id} - {kb_name}")
    return {"success": True, "message": f"知识库「{kb_name}」已删除"}