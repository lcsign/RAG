const API = 'http://localhost:8000/api';

const params = new URLSearchParams(location.search);
const kbId = params.get('kb_id');
const docId = params.get('doc_id');
const jumpStart = params.get('start') ? parseInt(params.get('start')) : null;
const jumpChunk = params.get('chunk') ? parseInt(params.get('chunk')) : null;

let docContent = '';
let chunkPositions = [];
let selectedText = '';
let pendingSelectedText = ''; // 等待用户输入问题的选中内容
let isStreaming = false;

// ══════════════════════════════
// localStorage 对话记录
// ══════════════════════════════
function getChatStorageKey() {
    return `reader_chat_${kbId}_${docId}`;
}

function saveChatToStorage(messages) {
    try {
        localStorage.setItem(getChatStorageKey(), JSON.stringify(messages));
    } catch (e) {}
}

function loadChatFromStorage() {
    try {
        const raw = localStorage.getItem(getChatStorageKey());
        return raw ? JSON.parse(raw) : [];
    } catch (e) { return []; }
}

// ══════════════════════════════
// 初始化：加载文档
// ══════════════════════════════
async function initReader() {
    if (!kbId || !docId) {
        document.getElementById('readerDocName').textContent = '参数缺失';
        document.getElementById('readerLoading').innerHTML = '<span style="color:var(--red)">缺少 kb_id 或 doc_id 参数</span>';
        return;
    }
    try {
        const res = await fetch(`${API}/document_content/${docId}?kb_id=${kbId}`);
        const data = await res.json();
        if (!data.success) {
            document.getElementById('readerLoading').innerHTML = '<span style="color:var(--red)">文档加载失败</span>';
            return;
        }
        docContent = data.content;
        chunkPositions = data.chunks;
        document.getElementById('readerDocName').textContent = data.document_name;
        document.getElementById('readerChunkCount').textContent = `${chunkPositions.length} 个分块`;
        document.title = `${data.document_name} - 阅读`;
        renderContent();
        if (jumpChunk !== null) {
            setTimeout(() => jumpToChunkIndex(jumpChunk), 150);
        } else if (jumpStart !== null) {
            setTimeout(() => jumpToChar(jumpStart), 150);
        }
        restoreChatHistory();
    } catch (e) {
        document.getElementById('readerLoading').innerHTML = `<span style="color:var(--red)">加载失败：${e.message}</span>`;
    }
}

// ══════════════════════════════
// 恢复对话历史
// ══════════════════════════════
function restoreChatHistory() {
    const history = loadChatFromStorage();
    if (history.length === 0) return;
    const messages = document.getElementById('readerChatMessages');
    messages.innerHTML = '';
    for (const item of history) {
        if (item.type === 'context') {
            const wrap = document.createElement('div');
            const label = document.createElement('div');
            label.className = 'context-bubble-label';
            label.textContent = '选中内容';
            const bubble = document.createElement('div');
            bubble.className = 'context-bubble';
            bubble.textContent = item.text;
            wrap.appendChild(label);
            wrap.appendChild(bubble);
            messages.appendChild(wrap);
        } else if (item.type === 'user') {
            const div = document.createElement('div');
            div.className = 'bubble-user-reader';
            div.textContent = item.text;
            messages.appendChild(div);
        } else if (item.type === 'ai') {
            const wrap = document.createElement('div');
            wrap.className = 'bubble-ai-reader';
            const label = document.createElement('div');
            label.className = 'bubble-label-reader';
            label.innerHTML = `<svg style="width:12px;height:12px;fill:currentColor;color:var(--accent)"><use href="#icon-chat"></use></svg> DeepSeek`;
            const inner = document.createElement('div');
            inner.className = 'bubble-ai-reader-inner';
            inner.textContent = item.text;
            wrap.appendChild(label);
            wrap.appendChild(inner);
            messages.appendChild(wrap);
        }
    }
    messages.scrollTop = messages.scrollHeight;
}

// ══════════════════════════════
// 渲染文档内容
// ══════════════════════════════
function renderContent() {
    const container = document.getElementById('readerContent');
    const loading = document.getElementById('readerLoading');
    let html = '';
    let cursor = 0;
    const sorted = [...chunkPositions].sort((a, b) => a.start_char - b.start_char);
    for (const chunk of sorted) {
        const start = chunk.start_char;
        const end = chunk.end_char;
        if (start > cursor) html += esc(docContent.slice(cursor, start));
        const text = docContent.slice(Math.min(start, docContent.length), Math.min(end, docContent.length));
        html += `<span class="chunk-highlight" id="chunk_${chunk.chunk_index}" data-start="${start}" data-end="${end}">${esc(text)}</span>`;
        cursor = end;
    }
    if (cursor < docContent.length) html += esc(docContent.slice(cursor));
    container.innerHTML = html;
    loading.style.display = 'none';
    container.style.display = 'block';
}

// ══════════════════════════════
// 跳转定位
// ══════════════════════════════
function jumpToChunkIndex(chunkIndex) {
    const el = document.getElementById(`chunk_${chunkIndex}`);
    if (!el) return;
    document.querySelectorAll('.chunk-highlight.active').forEach(e => e.classList.remove('active'));
    el.classList.add('active');
    el.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

function jumpToChar(startChar) {
    let target = null;
    let minDist = Infinity;
    for (const chunk of chunkPositions) {
        const dist = Math.abs(chunk.start_char - startChar);
        if (dist < minDist) { minDist = dist; target = chunk; }
    }
    if (!target) return;
    jumpToChunkIndex(target.chunk_index);
}

// ══════════════════════════════
// 划词弹窗
// ══════════════════════════════
document.addEventListener('mouseup', (e) => {
    if (e.target.closest('#selectionPopup')) return;
    const selection = window.getSelection();
    const text = selection ? selection.toString().trim() : '';
    if (text.length < 2) { hidePopup(); return; }
    selectedText = text;
    const range = selection.getRangeAt(0);
    const rect = range.getBoundingClientRect();
    const popup = document.getElementById('selectionPopup');
    const popupW = 280;
    let left = rect.left + (rect.width / 2) - (popupW / 2);
    left = Math.max(8, Math.min(left, window.innerWidth - popupW - 8));
    popup.style.left = left + 'px';
    popup.style.top = (rect.bottom + window.scrollY + 8) + 'px';
    popup.style.width = popupW + 'px';
    document.getElementById('popupSelectedText').textContent = `"${text.slice(0, 40)}${text.length > 40 ? '...' : ''}"`;
    popup.classList.add('show');
});

document.addEventListener('mousedown', (e) => {
    if (!e.target.closest('#selectionPopup')) {
        document.getElementById('selectionPopup').classList.remove('show');
        setTimeout(() => { selectedText = ''; }, 300);
    }
});

function hidePopup() {
    document.getElementById('selectionPopup').classList.remove('show');
    selectedText = '';
}

// ══════════════════════════════
// 划词提问：显示选中内容，等待用户输入问题
// ══════════════════════════════
function askSelection() {
    const text = selectedText;
    document.getElementById('selectionPopup').classList.remove('show');
    setTimeout(() => { selectedText = ''; }, 300);
    if (!text) return;

    // 保存待用的选中内容
    pendingSelectedText = text;

    const messages = document.getElementById('readerChatMessages');
    const empty = messages.querySelector('.reader-chat-empty');
    if (empty) empty.remove();

    // 显示选中内容气泡
    const wrap = document.createElement('div');
    const label = document.createElement('div');
    label.className = 'context-bubble-label';
    label.textContent = '选中内容';
    const bubble = document.createElement('div');
    bubble.className = 'context-bubble';
    bubble.textContent = text;
    wrap.appendChild(label);
    wrap.appendChild(bubble);
    messages.appendChild(wrap);
    messages.scrollTop = messages.scrollHeight;

    // 存入历史
    const history = loadChatFromStorage();
    history.push({ type: 'context', text });
    saveChatToStorage(history);

    // 输入框提示并聚焦，等待用户输入问题
    const input = document.getElementById('readerInput');
    input.placeholder = '针对选中内容提问，或直接回车解释...';
    input.focus();
}

// ══════════════════════════════
// 添加用户气泡
// ══════════════════════════════
function appendUserBubble(text) {
    const messages = document.getElementById('readerChatMessages');
    const empty = messages.querySelector('.reader-chat-empty');
    if (empty) empty.remove();
    const div = document.createElement('div');
    div.className = 'bubble-user-reader';
    div.textContent = text;
    messages.appendChild(div);
    messages.scrollTop = messages.scrollHeight;
    return div;
}

// ══════════════════════════════
// 添加 AI 气泡，返回 innerEl
// ══════════════════════════════
function appendAIBubble(tid) {
    const messages = document.getElementById('readerChatMessages');
    const wrap = document.createElement('div');
    wrap.className = 'bubble-ai-reader';
    wrap.id = tid;
    const label = document.createElement('div');
    label.className = 'bubble-label-reader';
    label.innerHTML = `<svg style="width:12px;height:12px;fill:currentColor;color:var(--accent)"><use href="#icon-chat"></use></svg> DeepSeek`;
    const inner = document.createElement('div');
    inner.className = 'bubble-ai-reader-inner';
    inner.id = `${tid}_inner`;
    inner.innerHTML = `<div class="thinking"><div class="dots"><span></span><span></span><span></span></div> 正在分析...</div>`;
    wrap.appendChild(label);
    wrap.appendChild(inner);
    messages.appendChild(wrap);
    messages.scrollTop = messages.scrollHeight;
    return inner;
}

// ══════════════════════════════
// 发送问题
// ══════════════════════════════
async function sendReaderQuestion() {
    if (isStreaming) return;

    const input = document.getElementById('readerInput');
    const userQ = input.value.trim();
    const contextText = pendingSelectedText;

    // 两者都空则不发送
    if (!contextText && !userQ) return;

    // 清空 pending
    pendingSelectedText = '';
    input.placeholder = '输入问题...';
    input.value = '';
    input.style.height = 'auto';

    // 显示用户气泡
    const displayText = userQ || '请解释选中内容';
    appendUserBubble(displayText);

    // 存用户消息到历史
    const history = loadChatFromStorage();
    history.push({ type: 'user', text: displayText });
    saveChatToStorage(history);

    const tid = 'r_' + Date.now();
    const innerEl = appendAIBubble(tid);

    const sendBtn = document.getElementById('readerSendBtn');
    sendBtn.disabled = true;
    isStreaming = true;

    let fullAnswer = '';
    let firstDelta = true;

    try {
        const res = await fetch(`${API}/reader_qa`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                selected_text: contextText,
                question: userQ,
                kb_id: kbId,
                document_id: docId
            })
        });

        if (!res.ok) throw new Error(`HTTP ${res.status}`);

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop();

            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                const raw = line.slice(6).trim();
                if (!raw) continue;
                let evt;
                try { evt = JSON.parse(raw); } catch { continue; }

                if (evt.type === 'delta') {
                    if (firstDelta) { innerEl.textContent = ''; firstDelta = false; }
                    fullAnswer += evt.text;
                    innerEl.textContent = fullAnswer;
                    const cursor = document.createElement('span');
                    cursor.className = 'streaming-cursor';
                    innerEl.appendChild(cursor);
                    document.getElementById('readerChatMessages').scrollTop = 999999;
                } else if (evt.type === 'done') {
                    innerEl.textContent = fullAnswer;
                    // 存 AI 回答到历史
                    const h = loadChatFromStorage();
                    h.push({ type: 'ai', text: fullAnswer });
                    saveChatToStorage(h);
                } else if (evt.type === 'error') {
                    innerEl.textContent = evt.message || '请求失败';
                    innerEl.style.color = 'var(--red)';
                }
            }
        }
    } catch (e) {
        innerEl.textContent = `请求失败：${e.message}`;
        innerEl.style.color = 'var(--red)';
    }

    sendBtn.disabled = false;
    isStreaming = false;
    document.getElementById('readerChatMessages').scrollTop = 999999;
}

// ══════════════════════════════
// 清空对话
// ══════════════════════════════
function clearReaderChat() {
    localStorage.removeItem(getChatStorageKey());
    const messages = document.getElementById('readerChatMessages');
    messages.innerHTML = '';
    const empty = document.createElement('div');
    empty.className = 'reader-chat-empty';
    empty.innerHTML = '选中文档中的文字可直接提问<br><small style="color:var(--text-muted)">或在下方输入框自由提问</small>';
    messages.appendChild(empty);
    pendingSelectedText = '';
    document.getElementById('readerInput').placeholder = '输入问题...';
}

// ══════════════════════════════
// 工具函数
// ══════════════════════════════
function esc(text) {
    const d = document.createElement('div');
    d.textContent = String(text);
    return d.innerHTML;
}

function autoResizeReader(el) {
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 120) + 'px';
}

document.getElementById('readerInput').addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendReaderQuestion();
    }
});

initReader();