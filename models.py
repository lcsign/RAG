# Pydantic 数据模型
from pydantic import BaseModel
from typing import List, Dict, Optional


class QARequest(BaseModel):
    question: str
    kb_id: str

class ReaderQARequest(BaseModel):
    selected_text: str = ""   # 可为空，为空时做普通问答
    question: str
    kb_id: str
    document_id: str

class CreateKBRequest(BaseModel):
    name: str

class RenameKBRequest(BaseModel):
    name: str

class ChatMessage(BaseModel):
    role: str
    content: str
    sources: Optional[List[Dict]] = None
    created_at: str