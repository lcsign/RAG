```markdown
# 忆栈 · 本地知识库问答系统

基于 RAG（检索增强生成）技术的本地化知识库平台，支持文档上传、语义问答、阅读批注、播客生成等功能，面向无法访问 NotebookLM 的中文用户设计。

---

## 功能概览

- **知识库管理** — 创建多个独立知识库，文档互相隔离
- **文档上传** — 支持 TXT / PDF / DOCX，自动分块向量化
- **智能问答** — 基于文档内容的多轮对话，附参考来源
- **双模式搜索** — 关键词精确搜索 + 语义相似度搜索
- **文档总结** — 均匀采样全文，一键生成结构化摘要
- **阅读模式** — 在线阅读原文，划词即可提问
- **播客生成** — 将文档转换为双人对话音频（MP3）

---

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端框架 | FastAPI + Python |
| 向量数据库 | ChromaDB |
| Embedding 模型 | BAAI/bge-m3（SiliconFlow） |
| 大语言模型 | DeepSeek V4 Flash |
| TTS 合成 | SiliconFlow CosyVoice2 |
| 前端 | 原生 HTML / CSS / JavaScript |

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
pip install python-dotenv
```

同时需要安装 [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) 并将 `bin` 目录加入系统 PATH（播客功能依赖）。

### 2. 配置环境变量

将 `.env.example` 复制为 `.env`，填入对应 API Key：

```bash
cp .env.example .env
```

```
SILICONFLOW_API_KEY=你的SiliconFlow密钥
DEEPSEEK_API_KEY=你的DeepSeek密钥
```

API Key 获取地址：
- SiliconFlow：https://siliconflow.cn
- DeepSeek：https://platform.deepseek.com

### 3. 启动服务

```bash
cd chunking
python main.py
```

浏览器访问 http://localhost:8000

---

## 目录结构

```
chunking/
├── main.py              # 应用入口
├── config.py            # 配置与常量
├── models.py            # 数据模型
├── storage.py           # 存储管理
├── chunker.py           # 文本分块
├── embeddings.py        # 向量化
├── routers/             # API 路由
│   ├── kb.py            # 知识库接口
│   ├── documents.py     # 文档接口
│   ├── chat.py          # 对话接口
│   ├── reader.py        # 阅读接口
│   ├── podcast.py       # 播客接口
│   └── misc.py          # 其他接口
├── static/              # 前端静态文件
├── templates/           # HTML 模板
└── kb_data/             # 知识库数据（运行时生成）
```

---

## 注意事项

- `kb_data/`、`chroma_data/`、`podcast_cache/` 为运行时生成目录，无需手动创建
- 播客生成耗时较长（约 1~5 分钟），生成后自动缓存
- 建议单个文档不超过 50 万字，分块大小默认 1000 字符
```