# 阅读模块接口：获取文档原文和分块位置
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from storage import load_kb_index, get_kb_storage_dir, kb_storage

router = APIRouter()


@router.get("/reader")
async def reader_page():
    return FileResponse("static/reader.html")


@router.get("/api/document_content/{document_id}")
async def get_document_content(document_id: str, kb_id: str = Query(...)):
    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")

    chunks = kb_storage.get_chunks(kb_id, document_id)
    if chunks is None:
        raise HTTPException(status_code=404, detail="文档不存在")

    # 按 chunk_index 排序，拼接全文
    chunks_sorted = sorted(chunks, key=lambda c: c["chunk_index"])

    # 重建全文和分块位置索引
    full_content = ""
    chunk_positions = []
    for chunk in chunks_sorted:
        start = chunk.get("start_char", len(full_content))
        end = chunk.get("end_char", start + len(chunk["content"]))
        chunk_positions.append({
            "chunk_index": chunk["chunk_index"],
            "chunk_id": chunk["chunk_id"],
            "start_char": start,
            "end_char": end
        })

    # 用第一个分块的 document_name
    doc_name = chunks_sorted[0]["document_name"]

    # 按 start_char 顺序拼接全文（去重叠部分）
    full_content = chunks_sorted[0]["content"]
    for i in range(1, len(chunks_sorted)):
        prev = chunks_sorted[i - 1]
        curr = chunks_sorted[i]
        prev_end = prev.get("end_char", len(full_content))
        curr_start = curr.get("start_char", prev_end)
        # 如果有重叠直接接续，没有重叠加换行
        if curr_start >= prev_end:
            full_content += "\n" + curr["content"]
        else:
            full_content += curr["content"][prev_end - curr_start:]

    return {
        "success": True,
        "document_id": document_id,
        "document_name": doc_name,
        "content": full_content,
        "chunks": chunk_positions
    }