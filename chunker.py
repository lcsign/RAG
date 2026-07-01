# 文本分块器
import uuid
from datetime import datetime
from typing import List, Dict

from langchain.text_splitter import RecursiveCharacterTextSplitter


class TextChunker:
    def __init__(self, chunk_size=1000, overlap=200):
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size, chunk_overlap=overlap,
            separators=["\n\n", "\n", "。！？", "，", " ", ""]
        )

    def chunk_text(self, text: str, doc_id: str, doc_name: str) -> List[Dict]:
        chunks_list = self.splitter.split_text(text)
        chunks_data, char_pos = [], 0
        for idx, ct in enumerate(chunks_list):
            chunks_data.append({
                "chunk_id": str(uuid.uuid4()),
                "document_id": doc_id,
                "document_name": doc_name,
                "chunk_index": idx,
                "content": ct,
                "start_char": char_pos,
                "end_char": char_pos + len(ct),
                "tokens_count": len(ct),
                "created_at": datetime.now().isoformat()
            })
            char_pos += len(ct)
        return chunks_data