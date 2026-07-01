# 向量化相关：获取embedding、存储向量、删除向量
import httpx
from typing import List, Dict

from config import (
    SILICONFLOW_API_KEY, EMBEDDING_MODEL, EMBEDDING_URL,
    ops_logger
)
from storage import get_kb_collection


async def get_embedding(text: str) -> List[float]:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            EMBEDDING_URL,
            headers={"Authorization": f"Bearer {SILICONFLOW_API_KEY}"},
            json={"model": EMBEDDING_MODEL, "input": text}
        )
        return response.json()["data"][0]["embedding"]


async def vectorize_and_store(kb_id: str, chunks: List[Dict]) -> int:
    collection = get_kb_collection(kb_id)
    success_count = 0
    for chunk in chunks:
        try:
            embedding = await get_embedding(chunk["content"])
            collection.add(
                ids=[chunk["chunk_id"]],
                embeddings=[embedding],
                documents=[chunk["content"]],
                metadatas=[{
                    "document_id": chunk["document_id"],
                    "document_name": chunk["document_name"],
                    "chunk_index": chunk["chunk_index"]
                }]
            )
            success_count += 1
        except Exception as e:
            ops_logger.error(f"Vectorize error: {str(e)}")
    return success_count


async def delete_vectors_by_document(kb_id: str, document_id: str):
    try:
        collection = get_kb_collection(kb_id)
        results = collection.get(where={"document_id": document_id})
        if results and results["ids"]:
            collection.delete(ids=results["ids"])
    except Exception as e:
        ops_logger.error(f"Delete vectors error: {str(e)}")