# 入口文件：初始化app、注册路由、挂载静态文件、启动
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from routers import kb, documents, chat, misc, reader, podcast

app = FastAPI(title="RAG Knowledge Base System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# 挂载静态文件目录
app.mount("/static", StaticFiles(directory="static"), name="static")

# 注册各模块路由
app.include_router(kb.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(misc.router)
app.include_router(reader.router)
app.include_router(podcast.router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)