# 播客生成接口：DeepSeek分段生成对话稿 + SiliconFlow TTS 合成双人音频
import json
import re
import gc
import tempfile
from pathlib import Path
from datetime import datetime

import httpx
from pydub import AudioSegment

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from starlette.responses import Response

from config import ops_logger, DEEPSEEK_API_KEY, DEEPSEEK_URL, DEEPSEEK_MODEL, SILICONFLOW_API_KEY
from storage import kb_storage, load_kb_index

router = APIRouter()

# SiliconFlow TTS 配置
SILICONFLOW_TTS_URL = "https://api.siliconflow.cn/v1/audio/speech"
TTS_MODEL = "FunAudioLLM/CosyVoice2-0.5B"

# 音频缓存目录
PODCAST_CACHE_DIR = Path("podcast_cache")
PODCAST_CACHE_DIR.mkdir(exist_ok=True)

# 主持人姓名与对应音色（CosyVoice2 预置音色）
HOST_A_NAME = "可可"
HOST_B_NAME = "老黄"
VOICE_A = "FunAudioLLM/CosyVoice2-0.5B:alex"  # 女声
VOICE_B = "FunAudioLLM/CosyVoice2-0.5B:david"   # 男声

# 时长控制：根据分块数量动态计算对话行数
MIN_LINES = 8        # 1分钟下限
MAX_LINES = 100      # 12分钟上限
MIN_CHUNKS_REF = 2   # 参考下限：2块对应MIN_LINES
MAX_CHUNKS_REF = 60  # 参考上限：60块及以上对应MAX_LINES

# 分段控制：每段最大字符数、最多处理段数（控制成本上限）
MAX_CHARS_PER_SEGMENT = 2000
MAX_SEGMENTS = 12


def calc_target_lines_by_chunks(chunk_count: int) -> int:
    """根据向量化后的分块数量动态计算目标对话行数，按比例插值"""
    if chunk_count <= MIN_CHUNKS_REF:
        return MIN_LINES
    if chunk_count >= MAX_CHUNKS_REF:
        return MAX_LINES
    ratio = (chunk_count - MIN_CHUNKS_REF) / (MAX_CHUNKS_REF - MIN_CHUNKS_REF)
    target = MIN_LINES + ratio * (MAX_LINES - MIN_LINES)
    return round(target)


def split_content_into_segments(content: str, max_chars: int = MAX_CHARS_PER_SEGMENT) -> list[str]:
    """把长文档按段落切成多块，避免单次生成行数固定不随文档长度变化"""
    paragraphs = [p for p in content.split('\n') if p.strip()]
    segments = []
    current = ""
    for p in paragraphs:
        if current and len(current) + len(p) > max_chars:
            segments.append(current)
            current = p
        else:
            current = current + "\n" + p if current else p
    if current:
        segments.append(current)
    return segments if segments else [content]


def parse_script(script_text: str) -> list[dict]:
    """解析对话稿，返回 [{"speaker": "A"/"B", "text": "..."}]"""
    lines = []
    name_prefix_pattern = re.compile(
        rf'^({re.escape(HOST_A_NAME)}|{re.escape(HOST_B_NAME)})[：:]\s*'
    )
    for line in script_text.strip().split('\n'):
        line = line.strip()
        if not line:
            continue
        if line.startswith('[A]'):
            text = line[3:].strip()
            text = re.sub(r'^\[?[AB]\]?\s*', '', text).strip()
            text = name_prefix_pattern.sub('', text)
            if text:
                lines.append({"speaker": "A", "text": text})
        elif line.startswith('[B]'):
            text = line[3:].strip()
            text = re.sub(r'^\[?[AB]\]?\s*', '', text).strip()
            text = name_prefix_pattern.sub('', text)
            if text:
                lines.append({"speaker": "B", "text": text})
    return lines


async def call_deepseek(prompt: str, max_tokens: int = 2000) -> str:
    """统一的 DeepSeek 调用函数"""
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            DEEPSEEK_URL,
            headers={
                "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": DEEPSEEK_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
                "temperature": 0.8
            }
        )
        result = response.json()
        if "choices" not in result:
            raise Exception(f"DeepSeek API 错误: {result}")
        return result["choices"][0]["message"]["content"].strip()


async def generate_script_for_segment(
    segment_text: str, doc_name: str,
    segment_index: int, total_segments: int,
    lines_per_segment: int
) -> str:
    """为单个文档段落生成对话片段"""
    if total_segments == 1:
        context_note = "这是完整的一段内容，需要主持人自然地打招呼引入话题，充分讨论后再总结收尾。"
    elif segment_index == 0:
        context_note = "这是节目的开头部分，需要两位主持人自然地打招呼并引入今天的话题，然后开始讨论这部分内容。结尾不需要总结全篇，因为后面还有内容。开场打招呼方式要自然随意，像日常聊天一样，不要刻意喊对方名字。"
    elif segment_index == total_segments - 1:
        context_note = "这是节目的最后一部分，直接承接上文继续讨论这部分内容，讨论完后需要简短总结全篇并说告别语，不需要重新打招呼。"
    else:
        context_note = "这是节目的中间部分，直接承接上文内容继续讨论这部分内容，不需要开场白也不需要总结收尾，自然过渡进入即可。"

    prompt = f"""你是专业播客编剧，正在为节目的第{segment_index + 1}/{total_segments}段生成对话脚本。

两位主持人：
- {HOST_A_NAME}（女主持人）：活泼开朗，善于提问和互动
- {HOST_B_NAME}（男主持人）：稳重博学，负责深入讲解

{context_note}

要求：
1. 对话中可以自然地互相称呼对方的名字「{HOST_A_NAME}」「{HOST_B_NAME}」，但不要刻意频繁使用，正常聊天中大多数话不需要叫对方名字，只在自然引起注意、强调、或转折时偶尔提及即可，绝对不能用字母代称，也绝对不要把两个名字连在一起说（比如不要出现"{HOST_A_NAME}{HOST_B_NAME}"这种连读写法）
2. 【重要】每句台词只写说话内容本身，绝对不要在台词开头加"{HOST_A_NAME}："或"{HOST_B_NAME}："这种自报姓名前缀
3. 风格轻松自然，像朋友聊天，可以举例、类比、追问、惊讶、感叹，让对话生动有节奏
4. 【重要】这一段必须生成约 {lines_per_segment} 行对话（允许±15%误差），要把这段内容的细节充分展开讨论，不要因为内容简单就草草几句带过，可以追问细节、举例说明、表达感想来扩充对话量
5. 每行格式严格为：[A] 内容 或 [B] 内容
6. 每行不超过80字，符合口语习惯
7. 只输出对话内容本身，不要任何其他说明文字、标题或注释

本段文档内容：
{segment_text}"""

    return await call_deepseek(prompt, max_tokens=2500)


async def generate_script(doc_content: str, doc_name: str, target_lines: int) -> str:
    """分段生成完整对话稿，确保行数随文档长度增长"""
    segments = split_content_into_segments(doc_content)

    if len(segments) > MAX_SEGMENTS:
        step = len(segments) / MAX_SEGMENTS
        merged = []
        i = 0.0
        while round(i) < len(segments):
            start = round(i)
            end = round(i + step)
            merged.append("\n".join(segments[start:end]))
            i += step
        segments = merged

    lines_per_segment = max(4, target_lines // len(segments))

    all_scripts = []
    for i, seg in enumerate(segments):
        seg_script = await generate_script_for_segment(seg, doc_name, i, len(segments), lines_per_segment)
        all_scripts.append(seg_script)
        ops_logger.info(f"Podcast segment {i+1}/{len(segments)} done, target_lines: {lines_per_segment}")

    return "\n".join(all_scripts)


async def text_to_speech(text: str, voice: str, output_path: str, speed: float = 1.0):
    """SiliconFlow TTS 单句合成"""
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            SILICONFLOW_TTS_URL,
            headers={
                "Authorization": f"Bearer {SILICONFLOW_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": TTS_MODEL,
                "input": text,
                "voice": voice,
                "response_format": "mp3",
                "speed": speed
            }
        )
        if response.status_code != 200:
            raise Exception(f"TTS 合成失败: {response.text[:200]}")
        with open(output_path, 'wb') as f:
            f.write(response.content)


async def generate_audio(script_lines: list[dict], output_path: str, speed: float = 1.0):
    """逐句合成音频并合并"""
    temp_dir = Path(tempfile.mkdtemp())
    segments = []

    silence = AudioSegment.silent(duration=300)
    turn_silence = AudioSegment.silent(duration=500)

    prev_speaker = None
    for i, line in enumerate(script_lines):
        speaker = line["speaker"]
        text = line["text"]
        voice = VOICE_A if speaker == "A" else VOICE_B
        temp_file = str(temp_dir / f"line_{i}.mp3")

        await text_to_speech(text, voice, temp_file, speed)

        seg = AudioSegment.from_mp3(temp_file)

        if prev_speaker and prev_speaker != speaker:
            segments.append(turn_silence)
        elif prev_speaker:
            segments.append(silence)

        segments.append(seg)
        prev_speaker = speaker

    if not segments:
        raise Exception("没有生成任何音频片段")

    combined = segments[0]
    for seg in segments[1:]:
        combined += seg

    # 统一采样率，写入Xing头确保mp3帧索引完整，支持任意位置跳转
    combined = combined.set_frame_rate(44100).set_channels(1)
    combined.export(
        output_path,
        format="mp3",
        bitrate="128k",
        parameters=["-write_xing", "1", "-ar", "44100"]
    )
    del combined
    gc.collect()

    for f in temp_dir.iterdir():
        f.unlink()
    temp_dir.rmdir()


@router.get("/api/podcast/{document_id}")
async def get_podcast(document_id: str, kb_id: str = Query(...)):
    """检查播客缓存是否存在"""
    cache_file = PODCAST_CACHE_DIR / f"{kb_id}_{document_id}.mp3"
    script_file = PODCAST_CACHE_DIR / f"{kb_id}_{document_id}_script.json"

    if cache_file.exists() and script_file.exists():
        with open(script_file, 'r', encoding='utf-8') as f:
            script_data = json.load(f)
        return {
            "success": True,
            "cached": True,
            "document_name": script_data["document_name"],
            "total_lines": script_data["total_lines"],
            "created_at": script_data["created_at"]
        }
    return {"success": True, "cached": False}


@router.post("/api/podcast/{document_id}")
async def create_podcast(document_id: str, kb_id: str = Query(...), speed: float = Query(1.0)):
    """生成播客音频"""
    kb_index = load_kb_index()
    if kb_id not in kb_index["knowledge_bases"]:
        raise HTTPException(status_code=404, detail="知识库不存在")

    chunks = kb_storage.get_chunks(kb_id, document_id)
    if not chunks:
        raise HTTPException(status_code=404, detail="文档不存在或无分块")

    doc_name = chunks[0]["document_name"]
    cache_file = PODCAST_CACHE_DIR / f"{kb_id}_{document_id}.mp3"
    script_file = PODCAST_CACHE_DIR / f"{kb_id}_{document_id}_script.json"

    if cache_file.exists():
        return {"success": True, "cached": True, "download_url": f"/api/podcast/{document_id}/download?kb_id={kb_id}"}

    try:
        sorted_chunks = sorted(chunks, key=lambda c: c["chunk_index"])
        full_content = "\n".join(c["content"] for c in sorted_chunks)
        chunk_count = len(sorted_chunks)

        target_lines = calc_target_lines_by_chunks(chunk_count)
        ops_logger.info(f"Podcast [{kb_id}] doc: {doc_name}, chunks: {chunk_count}, target_lines: {target_lines}")

        script_text = await generate_script(full_content, doc_name, target_lines)
        script_lines = parse_script(script_text)

        if len(script_lines) < 5:
            raise Exception(f"对话稿解析失败，只得到 {len(script_lines)} 行")

        await generate_audio(script_lines, str(cache_file), speed)

        with open(script_file, 'w', encoding='utf-8') as f:
            json.dump({
                "document_id": document_id,
                "document_name": doc_name,
                "total_lines": len(script_lines),
                "script": script_lines,
                "created_at": datetime.now().isoformat()
            }, f, ensure_ascii=False, indent=2)

        ops_logger.info(f"Podcast generated: {doc_name}, lines: {len(script_lines)}")
        return {
            "success": True,
            "cached": False,
            "document_name": doc_name,
            "total_lines": len(script_lines),
            "download_url": f"/api/podcast/{document_id}/download?kb_id={kb_id}"
        }

    except Exception as e:
        ops_logger.error(f"Podcast error: {str(e)}")
        if cache_file.exists():
            cache_file.unlink()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/podcast/{document_id}/script")
async def get_podcast_script(document_id: str, kb_id: str = Query(...)):
    """查看播客文字稿"""
    script_file = PODCAST_CACHE_DIR / f"{kb_id}_{document_id}_script.json"
    if not script_file.exists():
        raise HTTPException(status_code=404, detail="文字稿不存在")
    with open(script_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return {"success": True, **data}


@router.get("/api/podcast/{document_id}/download")
async def download_podcast(document_id: str, kb_id: str = Query(...), request: Request = None):
    """下载播客音频文件，手动支持 Range 请求以便拖动进度条"""
    cache_file = PODCAST_CACHE_DIR / f"{kb_id}_{document_id}.mp3"
    if not cache_file.exists():
        raise HTTPException(status_code=404, detail="播客文件不存在，请先生成")

    file_size = cache_file.stat().st_size
    range_header = request.headers.get("range") if request else None

    if range_header:
        range_value = range_header.replace("bytes=", "").split("-")
        start = int(range_value[0]) if range_value[0] else 0
        end = int(range_value[1]) if len(range_value) > 1 and range_value[1] else file_size - 1
        end = min(end, file_size - 1)
        chunk_size = end - start + 1

        with open(cache_file, "rb") as f:
            f.seek(start)
            data = f.read(chunk_size)

        return Response(
            content=data,
            status_code=206,
            media_type="audio/mpeg",
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(chunk_size),
            }
        )

    with open(cache_file, "rb") as f:
        data = f.read()
    return Response(
        content=data,
        media_type="audio/mpeg",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
        }
    )


@router.delete("/api/podcast/{document_id}")
async def delete_podcast(document_id: str, kb_id: str = Query(...)):
    """删除播客缓存"""
    cache_file = PODCAST_CACHE_DIR / f"{kb_id}_{document_id}.mp3"
    script_file = PODCAST_CACHE_DIR / f"{kb_id}_{document_id}_script.json"
    for f in [cache_file, script_file]:
        if f.exists():
            f.unlink()
    return {"success": True, "message": "播客缓存已删除"}