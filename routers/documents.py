# 文档管理接口：上传、列表、分块、搜索、向量搜索、统计、总结
import hashlib
import uuid
import json
from datetime import datetime

import httpx
from fastapi import APIRouter, HTTPException, UploadFile, File, Query

from config import DEEPSEEK_API_KEY, DEEPSEEK_URL, ops_logger
from storage import (
    load_kb_index, save_kb_index,
    get_kb_collection, get_kb_storage_dir, kb_storage
)
from chunker import TextChunker
from embeddings import get_embedding, vectorize_and_store, delete_vectors_by_document

router = APIRouter()


@router.post("/api/upload")
async def upload_document(file: UploadFile = File(...), kb_id: str = Query(...),
                          chunk_size: int = Query(1000), chunk_overlap: int = Query(200)):
    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")
    try:
        content = await file.read()
        file_hash = hashlib.md5(content).hexdigest()
        file_ext = file.filename.lower().split('.')[-1]
        if file_ext == 'pdf':
            try:
                import PyPDF2
                from io import BytesIO
                pdf_reader = PyPDF2.PdfReader(BytesIO(content))
                text = ''.join(p.extract_text() + '\n' for p in pdf_reader.pages)
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"PDF 解析失败: {str(e)}")
        elif file_ext == 'docx':
            try:
                from docx import Document
                from io import BytesIO
                text = '\n'.join(p.text for p in Document(BytesIO(content)).paragraphs)
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"DOCX 解析失败: {str(e)}")
        else:
            try:
                text = content.decode('utf-8')
            except:
                text = content.decode('gbk', errors='ignore')
        if not text.strip():
            raise HTTPException(status_code=400, detail="文件为空")
        document_id = str(uuid.uuid4())
        chunks = TextChunker(chunk_size, chunk_overlap).chunk_text(text, document_id, file.filename)
        kb_storage.save_chunks(kb_id, chunks, {
            "document_id": document_id,
            "document_name": file.filename,
            "file_hash": file_hash,
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
            "created_at": datetime.now().isoformat()
        })
        vectorized_count = await vectorize_and_store(kb_id, chunks)
        kb_index["knowledge_bases"][kb_id]["updated_at"] = datetime.now().isoformat()
        save_kb_index(kb_index)
        return {"success": True, "document_id": document_id, "document_name": file.filename,
                "total_chunks": len(chunks), "vectorized_chunks": vectorized_count}
    except HTTPException:
        raise
    except Exception as e:
        ops_logger.error(f"Upload error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/documents")
async def list_documents(kb_id: str = Query(...)):
    docs = kb_storage.get_all_documents(kb_id)
    return {"success": True, "total_documents": len(docs), "documents": docs}


@router.get("/api/chunks/{document_id}")
async def get_document_chunks(document_id: str, kb_id: str = Query(...)):
    chunks = kb_storage.get_chunks(kb_id, document_id)
    if chunks is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"success": True, "document_id": document_id, "total_chunks": len(chunks), "chunks": chunks}


@router.delete("/api/documents/{document_id}")
async def delete_document(document_id: str, kb_id: str = Query(...)):
    await delete_vectors_by_document(kb_id, document_id)
    # 删除总结缓存
    cache_file = get_kb_storage_dir(kb_id) / f"summary_{document_id}.json"
    if cache_file.exists():
        cache_file.unlink()
    if not kb_storage.delete_document(kb_id, document_id):
        raise HTTPException(status_code=404, detail="Document not found")
    return {"success": True, "message": f"Document {document_id} deleted"}


@router.get("/api/search")
async def search_chunks(kb_id: str = Query(...), q: str = Query(..., min_length=1)):
    results = kb_storage.search_chunks(kb_id, q)
    return {"success": True, "query": q, "total_results": len(results), "results": results}


@router.get("/api/vector_search")
async def vector_search(kb_id: str = Query(...), q: str = Query(..., min_length=1),
                        top_k: int = Query(5)):
    try:
        query_embedding = await get_embedding(q)
        collection = get_kb_collection(kb_id)
        total = collection.count()
        n = min(total, top_k) if total > 0 else 1
        results = collection.query(query_embeddings=[query_embedding], n_results=n)
        formatted = []
        if results and results["ids"] and results["ids"][0]:
            for i, chunk_id in enumerate(results["ids"][0]):
                formatted.append({
                    "chunk_id": chunk_id,
                    "content": results["documents"][0][i],
                    "document_name": results["metadatas"][0][i].get("document_name", ""),
                    "document_id": results["metadatas"][0][i].get("document_id", ""),
                    "chunk_index": results["metadatas"][0][i].get("chunk_index", 0),
                    "distance": results["distances"][0][i] if results.get("distances") else None
                })
        return {"success": True, "query": q, "total_results": len(formatted), "results": formatted}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/stats")
async def get_stats(kb_id: str = Query(...)):
    stats = kb_storage.get_stats(kb_id)
    docs = kb_storage.get_all_documents(kb_id)
    return {"success": True, "total_documents": len(docs),
            "total_chunks": stats["total_chunks"], "total_vectors": stats["total_vectors"]}


@router.get("/api/summarize/{document_id}")
async def summarize_document(document_id: str, kb_id: str = Query(...)):
    try:
        chunks = kb_storage.get_chunks(kb_id, document_id)
        if not chunks:
            raise HTTPException(status_code=404, detail="文档不存在或无分块")

        doc_name = chunks[0]['document_name']
        total = len(chunks)

        # 检查缓存，读取失败则删掉重新生成
        cache_file = get_kb_storage_dir(kb_id) / f"summary_{document_id}.json"
        if cache_file.exists():
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    cached = json.load(f)
                if cached.get("summary"):
                    ops_logger.info(f"Summarize cache hit [{kb_id}] doc: {doc_name}")
                    return {
                        "success": True,
                        "document_id": document_id,
                        "document_name": doc_name,
                        "total_chunks": total,
                        "sampled_chunks": cached["sampled_chunks"],
                        "summary": cached["summary"],
                        "cached": True
                    }
                else:
                    cache_file.unlink()
            except Exception:
                cache_file.unlink()

        MAX_SAMPLE = 12
        if total <= MAX_SAMPLE:
            sampled = chunks
        else:
            step = (total - 1) / (MAX_SAMPLE - 1)
            indices = sorted(set(round(i * step) for i in range(MAX_SAMPLE)))
            sampled = [chunks[i] for i in indices]

        context_parts = []
        for c in sampled:
            text = c['content'][:600]
            context_parts.append(f"【第{c['chunk_index']+1}块 / 共{total}块】\n{text}")
        context_text = "\n\n".join(context_parts)

        prompt = f"""你是一个文档分析助手。以下是文档《{doc_name}》的均匀采样片段（共 {len(sampled)} 段，覆盖全文）。

请基于这些片段生成一份结构化摘要，格式如下（严格按照这个格式输出，不要添加额外内容）：

## 主题
（一句话概括文档核心主题）

## 核心要点
- （要点1）
- （要点2）
- （要点3）
- （要点4，如有）
- （要点5，如有）

## 关键词
（5-8个关键词，逗号分隔）

## 适合人群
（这份文档适合哪类读者阅读）

---
文档片段：
{context_text}"""

        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                DEEPSEEK_URL,
                headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
                json={
                    "model": "deepseek-chat",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 800,
                    "temperature": 0.3
                })
            result = response.json()

        summary = result["choices"][0]["message"]["content"].strip()

        # 保存缓存
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump({
                "document_id": document_id,
                "document_name": doc_name,
                "sampled_chunks": len(sampled),
                "summary": summary,
                "created_at": datetime.now().isoformat()
            }, f, ensure_ascii=False, indent=2)

        ops_logger.info(f"Summarize [{kb_id}] doc: {doc_name}, sampled: {len(sampled)}/{total}")
        return {
            "success": True,
            "document_id": document_id,
            "document_name": doc_name,
            "total_chunks": total,
            "sampled_chunks": len(sampled),
            "summary": summary,
            "cached": False
        }
    except HTTPException:
        raise
    except Exception as e:
        ops_logger.error(f"Summarize error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))