# 存储管理：知识库索引读写、对话历史读写、KBStorageManager
import json
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional

import chromadb
from chromadb.config import Settings

from config import (
    BASE_DIR, CHROMA_BASE_DIR, KB_INDEX_FILE,
    MAX_HISTORY_TURNS, ops_logger
)


# ============ 知识库索引 ============
def load_kb_index() -> Dict:
    if not KB_INDEX_FILE.exists():
        data = {"knowledge_bases": {}}
        save_kb_index(data)
        return data
    with open(KB_INDEX_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_kb_index(data: Dict):
    with open(KB_INDEX_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get_kb_storage_dir(kb_id: str) -> Path:
    d = BASE_DIR / kb_id
    d.mkdir(exist_ok=True)
    return d

def get_kb_chroma_dir(kb_id: str) -> str:
    d = Path(CHROMA_BASE_DIR) / kb_id
    d.mkdir(exist_ok=True)
    return str(d)

def get_kb_collection(kb_id: str):
    client = chromadb.PersistentClient(
        path=get_kb_chroma_dir(kb_id),
        settings=Settings(anonymized_telemetry=False)
    )
    return client.get_or_create_collection(
        name=f"kb_{kb_id}",
        metadata={"hnsw:space": "cosine"}
    )


# ============ 对话历史 ============
def get_chat_history_file(kb_id: str) -> Path:
    return get_kb_storage_dir(kb_id) / "chat_history.json"

def load_chat_history(kb_id: str) -> List[Dict]:
    f = get_chat_history_file(kb_id)
    if not f.exists():
        return []
    with open(f, 'r', encoding='utf-8') as fp:
        return json.load(fp)

def save_chat_history(kb_id: str, history: List[Dict]):
    with open(get_chat_history_file(kb_id), 'w', encoding='utf-8') as fp:
        json.dump(history, fp, ensure_ascii=False, indent=2)

def append_chat_message(kb_id: str, message: Dict):
    history = load_chat_history(kb_id)
    history.append(message)
    save_chat_history(kb_id, history)

def build_messages_with_history(kb_id: str, system_prompt: str, current_user_content: str) -> List[Dict]:
    history = load_chat_history(kb_id)
    pairs = []
    i = 0
    while i < len(history) - 1:
        if history[i]['role'] == 'user' and history[i+1]['role'] == 'assistant':
            pairs.append((history[i], history[i+1]))
            i += 2
        else:
            i += 1
    recent_pairs = pairs[-MAX_HISTORY_TURNS:]
    messages = [{"role": "system", "content": system_prompt}]
    for user_msg, asst_msg in recent_pairs:
        messages.append({"role": "user", "content": user_msg['content']})
        messages.append({"role": "assistant", "content": asst_msg['content']})
    messages.append({"role": "user", "content": current_user_content})
    return messages


# ============ KBStorageManager ============
class KBStorageManager:

    def _index_file(self, kb_id): return get_kb_storage_dir(kb_id) / "chunk_metadata.json"
    def _doc_index_file(self, kb_id): return get_kb_storage_dir(kb_id) / "document_index.json"

    def _ensure_index(self, kb_id):
        if not self._index_file(kb_id).exists():
            with open(self._index_file(kb_id), 'w', encoding='utf-8') as f:
                json.dump({"chunks": {}, "total_chunks": 0}, f, ensure_ascii=False, indent=2)
        if not self._doc_index_file(kb_id).exists():
            with open(self._doc_index_file(kb_id), 'w', encoding='utf-8') as f:
                json.dump({"documents": {}}, f, ensure_ascii=False, indent=2)

    def _load_index(self, kb_id):
        self._ensure_index(kb_id)
        with open(self._index_file(kb_id), 'r', encoding='utf-8') as f:
            return json.load(f)

    def _save_index(self, kb_id, data):
        with open(self._index_file(kb_id), 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _load_doc_index(self, kb_id):
        self._ensure_index(kb_id)
        with open(self._doc_index_file(kb_id), 'r', encoding='utf-8') as f:
            return json.load(f)

    def _save_doc_index(self, kb_id, data):
        with open(self._doc_index_file(kb_id), 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def save_chunks(self, kb_id: str, chunks: List[Dict], doc_metadata: Dict) -> str:
        storage_dir = get_kb_storage_dir(kb_id)
        document_id = doc_metadata['document_id']
        storage_file = f"chunks_{document_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(storage_dir / storage_file, 'w', encoding='utf-8') as f:
            json.dump({"document_id": document_id, "document_name": doc_metadata['document_name'],
                       "created_at": datetime.now().isoformat(), "chunks": chunks}, f, ensure_ascii=False, indent=2)
        index_data = self._load_index(kb_id)
        doc_metadata['storage_file'] = storage_file
        index_data['chunks'][document_id] = {"metadata": doc_metadata, "chunk_count": len(chunks), "storage_file": storage_file}
        index_data['total_chunks'] += len(chunks)
        self._save_index(kb_id, index_data)
        doc_index = self._load_doc_index(kb_id)
        doc_index['documents'][document_id] = {
            "document_name": doc_metadata['document_name'],
            "file_hash": doc_metadata['file_hash'],
            "total_chunks": len(chunks),
            "created_at": doc_metadata['created_at'],
            "storage_file": storage_file
        }
        self._save_doc_index(kb_id, doc_index)
        return storage_file

    def get_chunks(self, kb_id: str, document_id: str) -> Optional[List[Dict]]:
        index_data = self._load_index(kb_id)
        if document_id not in index_data['chunks']:
            return None
        with open(get_kb_storage_dir(kb_id) / index_data['chunks'][document_id]['storage_file'], 'r', encoding='utf-8') as f:
            return json.load(f)['chunks']

    def search_chunks(self, kb_id: str, query: str) -> List[Dict]:
        index_data = self._load_index(kb_id)
        storage_dir = get_kb_storage_dir(kb_id)
        results = []
        query_lower = query.lower()
        for doc_id, doc_info in index_data['chunks'].items():
            with open(storage_dir / doc_info['storage_file'], 'r', encoding='utf-8') as f:
                data = json.load(f)
            for chunk in data['chunks']:
                if query_lower in chunk['content'].lower():
                    idx = chunk['content'].lower().find(query_lower)
                    start, end = max(0, idx-100), min(len(chunk['content']), idx+len(query)+100)
                    results.append({**chunk, "document_id": doc_id,
                                    "matched_text": f"...{chunk['content'][start:end]}..."})
        return results

    def get_all_documents(self, kb_id: str) -> List[Dict]:
        doc_index = self._load_doc_index(kb_id)
        return [{"document_id": doc_id, **info} for doc_id, info in doc_index.get("documents", {}).items()]

    def delete_document(self, kb_id: str, document_id: str) -> bool:
        try:
            index_data = self._load_index(kb_id)
            doc_index = self._load_doc_index(kb_id)
            storage_dir = get_kb_storage_dir(kb_id)
            if document_id in index_data['chunks']:
                p = storage_dir / index_data['chunks'][document_id]['storage_file']
                if p.exists(): p.unlink()
                index_data['total_chunks'] -= index_data['chunks'][document_id]['chunk_count']
                del index_data['chunks'][document_id]
                self._save_index(kb_id, index_data)
            if document_id in doc_index['documents']:
                del doc_index['documents'][document_id]
                self._save_doc_index(kb_id, doc_index)
            return True
        except Exception as e:
            ops_logger.error(f"Delete doc error: {str(e)}")
            return False

    def get_stats(self, kb_id: str) -> Dict:
        try:
            index_data = self._load_index(kb_id)
            storage_dir = get_kb_storage_dir(kb_id)
            size_mb = sum(f.stat().st_size for f in storage_dir.glob('*.json')) / (1024*1024)
            vector_count = get_kb_collection(kb_id).count()
            return {"total_chunks": index_data.get('total_chunks', 0),
                    "total_vectors": vector_count, "storage_size_mb": round(size_mb, 2)}
        except:
            return {"total_chunks": 0, "total_vectors": 0, "storage_size_mb": 0}


kb_storage = KBStorageManager()