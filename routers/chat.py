# 对话接口：流式问答、对话历史查询和清空
import json
import asyncio
from datetime import datetime
from typing import AsyncIterator

import httpx
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from config import DEEPSEEK_API_KEY, DEEPSEEK_URL, ops_logger
from models import QARequest, ReaderQARequest
from storage import (
    load_kb_index, get_kb_collection,
    load_chat_history, save_chat_history,
    append_chat_message, build_messages_with_history
)
from embeddings import get_embedding

router = APIRouter()


@router.post("/api/qa")
async def qa(request: QARequest):
    question = request.question.strip()
    kb_id = request.kb_id

    if not question:
        raise HTTPException(status_code=400, detail="问题不能为空")

    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")

    try:
        query_embedding = await get_embedding(question)
        collection = get_kb_collection(kb_id)
        total_vectors = collection.count()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    if total_vectors == 0:
        async def no_content():
            yield f"data: {json.dumps({'type':'error','message':'该知识库暂无内容，请先上传文档'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(no_content(), media_type="text/event-stream")

    results = collection.query(query_embeddings=[query_embedding], n_results=min(total_vectors, 100))

    if not results or not results["ids"][0]:
        async def no_results():
            yield f"data: {json.dumps({'type':'error','message':'知识库中没有相关内容'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(no_results(), media_type="text/event-stream")

    contexts, sources = [], []
    for i, chunk_id in enumerate(results["ids"][0]):
        content = results["documents"][0][i]
        meta = results["metadatas"][0][i]
        similarity = round((1 - results["distances"][0][i]) * 100)
        contexts.append(f"【来源{i+1}：{meta['document_name']} 第{meta['chunk_index']+1}块】\n{content}")
        sources.append({
            "document_name": meta["document_name"],
            "document_id": meta.get("document_id", ""),
            "chunk_index": meta["chunk_index"],
            "similarity": similarity,
            "content": content[:150] + "..." if len(content) > 150 else content
        })
    sources = sources[:5]

    system_prompt = """你是一个知识渊博、善于表达的文档问答助手，拥有完整的多轮对话记忆。

核心行为准则：
1. 【代词与指代】回答前先完整回顾对话历史，准确理解"他们"、"它"、"上面提到的"、"刚才说的"等代词的指代对象，再组织回答。绝对不能因为当前问题表述模糊就说"无法确定指代"，应结合上下文主动推断。
2. 【回答长度】根据问题复杂度灵活调整：简单问题简洁作答，需要展开的问题充分展开，不要人为截断。涉及列举、对比、分析类问题，应尽可能完整覆盖。
3. 【内容边界】优先基于文档内容回答。若文档内容不足以完整回答，可以结合常识或背景知识适度补充，但需说明哪部分来自文档、哪部分是补充推断。不要轻易拒绝回答，先尽力回答再说明局限。
4. 【表述灵活】用户提问表述不精确时，主动理解用户意图并回答，而非纠错或拒绝。
5. 【格式】适当使用分点、加粗、换行提升可读性，但不要过度格式化。
6. 回答完毕后，另起一行输出 ===SUGGEST=== ，然后换行列出3个有价值的后续探索问题，每个问题单独一行，不加编号。"""

    context_text = "\n".join(contexts)
    current_user_content = f"""以下是从知识库中检索到的相关文档片段，请结合对话历史和这些内容回答问题。若问题中含有代词，请先从对话历史中确认其指代对象：

{context_text}

当前问题：{question}"""

    messages = build_messages_with_history(kb_id, system_prompt, current_user_content)

    async def stream_response() -> AsyncIterator[str]:
        yield f"data: {json.dumps({'type':'sources','sources':sources}, ensure_ascii=False)}\n\n"
        await asyncio.sleep(0)

        full_answer = ""
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                async with client.stream(
                    "POST", DEEPSEEK_URL,
                    headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
                    json={
                        "model": "deepseek-chat",
                        "messages": messages,
                        "max_tokens": 2500,
                        "temperature": 0.5,
                        "stream": True
                    }
                ) as resp:
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        raw = line[6:].strip()
                        if raw == "[DONE]":
                            break
                        try:
                            chunk_data = json.loads(raw)
                            delta = chunk_data["choices"][0].get("delta", {})
                            text = delta.get("content", "")
                            if text:
                                full_answer += text
                                yield f"data: {json.dumps({'type':'delta','text':text}, ensure_ascii=False)}\n\n"
                        except (json.JSONDecodeError, KeyError, IndexError):
                            continue

            clean_answer = full_answer.split('===SUGGEST===')[0].strip()
            now = datetime.now().isoformat()
            append_chat_message(kb_id, {"role": "user", "content": question, "sources": None, "created_at": now})
            append_chat_message(kb_id, {"role": "assistant", "content": clean_answer, "sources": sources, "created_at": now})
            ops_logger.info(f"QA stream [{kb_id}] question: {question[:50]}, answer_len: {len(clean_answer)}")
            yield f"data: {json.dumps({'type':'done','answer':full_answer}, ensure_ascii=False)}\n\n"

        except Exception as e:
            ops_logger.error(f"QA stream error: {str(e)}")
            yield f"data: {json.dumps({'type':'error','message':str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        stream_response(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.get("/api/chat_history")
async def get_chat_history(kb_id: str = Query(...)):
    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")
    history = load_chat_history(kb_id)
    return {"success": True, "kb_id": kb_id, "history": history}


@router.delete("/api/chat_history")
async def clear_chat_history(kb_id: str = Query(...)):
    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")
    save_chat_history(kb_id, [])
    return {"success": True, "message": "对话历史已清空"}


@router.post("/api/reader_qa")
async def reader_qa(request: ReaderQARequest):
    selected_text = request.selected_text.strip()
    question = request.question.strip()
    kb_id = request.kb_id
    document_id = request.document_id

    if not selected_text and not question:
        raise HTTPException(status_code=400, detail="问题不能为空")

    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")

    search_text = selected_text if selected_text else question
    extra_context = ""
    try:
        query_embedding = await get_embedding(search_text)
        collection = get_kb_collection(kb_id)
        total_vectors = collection.count()
        if total_vectors > 0:
            try:
                results = collection.query(
                    query_embeddings=[query_embedding],
                    n_results=min(total_vectors, 5),
                    where={"document_id": document_id}
                )
                if results and results["ids"][0]:
                    extra_context = "\n\n".join(results["documents"][0])
            except Exception:
                pass
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    if selected_text:
        user_content = f"""用户在阅读文档时选中了以下内容：

【选中内容】
{selected_text}

{"【文档相关上下文】" + chr(10) + extra_context if extra_context else ""}

{"【用户的问题】" + chr(10) + question if question else "请对选中内容进行详细解释说明。"}"""

        system_prompt = """你是一个专业的文档阅读助手，擅长深度解析文本内容。

行为准则：
1. 以用户选中的内容为核心，进行充分、详细的解释或回答。
2. 积极结合文档上下文补充说明，帮助用户理解选中内容的前因后果和深层含义。
3. 若文档上下文不足，可结合常识适度推断，但需说明。
4. 回答要有深度，不要浅尝辄止；涉及多个层面时逐一展开。
5. 始终用中文回答，语言自然流畅。"""
    else:
        user_content = f"""{"【文档相关上下文】" + chr(10) + extra_context + chr(10) + chr(10) if extra_context else ""}【用户的问题】
{question}"""

        system_prompt = """你是一个专业的文档阅读助手。

行为准则：
1. 基于文档内容充分回答问题，不要过早说"文档中没有"，先尽力搜寻相关内容。
2. 回答完整，涉及多个方面时逐一展开，不要截断。
3. 若文档内容确实不足，可结合常识补充，并说明来源。
4. 始终用中文回答，语言自然流畅。"""

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content}
    ]

    async def stream_response():
        yield f"data: {json.dumps({'type': 'start'}, ensure_ascii=False)}\n\n"
        await asyncio.sleep(0)

        full_answer = ""
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                async with client.stream(
                    "POST", DEEPSEEK_URL,
                    headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
                    json={
                        "model": "deepseek-chat",
                        "messages": messages,
                        "max_tokens": 2000,
                        "temperature": 0.5,
                        "stream": True
                    }
                ) as resp:
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        raw = line[6:].strip()
                        if raw == "[DONE]":
                            break
                        try:
                            chunk_data = json.loads(raw)
                            delta = chunk_data["choices"][0].get("delta", {})
                            text = delta.get("content", "")
                            if text:
                                full_answer += text
                                yield f"data: {json.dumps({'type': 'delta', 'text': text}, ensure_ascii=False)}\n\n"
                        except (json.JSONDecodeError, KeyError, IndexError):
                            continue

            ops_logger.info(f"ReaderQA [{kb_id}] doc: {document_id}, answer_len: {len(full_answer)}")
            yield f"data: {json.dumps({'type': 'done', 'answer': full_answer}, ensure_ascii=False)}\n\n"

        except Exception as e:
            ops_logger.error(f"ReaderQA stream error: {str(e)}")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        stream_response(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )