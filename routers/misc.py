# 杂项接口：建议问题、健康检查、前端页面
import httpx
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from config import DEEPSEEK_API_KEY, DEEPSEEK_URL, ops_logger
from storage import load_kb_index, get_kb_collection
from embeddings import get_embedding

router = APIRouter()


@router.get("/")
async def read_root():
    return FileResponse("templates/index.html")


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/api/suggest_questions")
async def suggest_questions(kb_id: str = Query(...)):
    try:
        kb_index = load_kb_index()
        if kb_id not in kb_index["knowledge_bases"]:
            raise HTTPException(status_code=404, detail="知识库不存在")

        collection = get_kb_collection(kb_id)
        total_vectors = collection.count()
        if total_vectors == 0:
            return {"success": False, "questions": [], "message": "知识库暂无内容"}

        seed_embedding = await get_embedding("这篇文档主要讲了什么内容")
        n = min(total_vectors, 10)
        results = collection.query(query_embeddings=[seed_embedding], n_results=n)
        if not results or not results["ids"][0]:
            return {"success": False, "questions": [], "message": "无法获取内容"}

        context_parts = []
        for i, chunk_id in enumerate(results["ids"][0]):
            content = results["documents"][0][i]
            meta = results["metadatas"][0][i]
            context_parts.append(f"【{meta['document_name']}】{content[:300]}")
        context_text = "\n\n".join(context_parts)

        prompt = f"""你是一个学习助手。根据以下文档内容，提炼出 5 个有价值、值得深入探讨的问题。

要求：
- 问题要具体，不要泛泛而谈
- 问题应该覆盖文档的不同方面
- 每个问题单独一行，不加编号和符号，只输出问题本身
- 只输出 5 个问题，不输出其他任何内容

文档内容：
{context_text}"""

        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                DEEPSEEK_URL,
                headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
                json={
                    "model": "deepseek-chat",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 300,
                    "temperature": 0.7
                })
            result = response.json()

        raw = result["choices"][0]["message"]["content"].strip()
        questions = [q.strip() for q in raw.split('\n') if q.strip()][:5]
        ops_logger.info(f"Suggest questions for KB [{kb_id}]: {len(questions)} generated")
        return {"success": True, "questions": questions}

    except HTTPException:
        raise
    except Exception as e:
        ops_logger.error(f"Suggest questions error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))