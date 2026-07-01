const API = 'http://localhost:8000/api';
let currentKbId = null;
let currentKbName = '';
let dialogMode = 'create';
let renameTargetId = null;
let currentSearchTab = 'kw';
let isStreaming = false;

// ══════════════════════════════
// 知识库列表
// ══════════════════════════════
async function loadKBList() {
    try {
        const res = await fetch(`${API}/kb`);
        const data = await res.json();
        const list = document.getElementById('kbList');
        if (!data.knowledge_bases || data.knowledge_bases.length === 0) {
            list.innerHTML = '<div class="kb-empty">暂无知识库<br>点击上方按钮新建</div>';
            return;
        }
        list.innerHTML = data.knowledge_bases.map(kb => `
            <div class="kb-item ${kb.kb_id === currentKbId ? 'active' : ''}" id="kbItem_${kb.kb_id}"
                 onclick="selectKB('${kb.kb_id}', '${escAttr(kb.name)}')">
                <svg class="icon kb-icon"><use href="#icon-book"></use></svg>
                <div class="kb-info">
                    <div class="kb-name">${esc(kb.name)}</div>
                    <div class="kb-meta">${kb.total_documents} 文档 · ${kb.total_vectors} 向量</div>
                </div>
                <div class="kb-actions">
                    <button class="kb-action-btn" title="重命名"
                        onclick="event.stopPropagation();openRenameDialog('${kb.kb_id}','${escAttr(kb.name)}')">
                        <svg class="icon"><use href="#icon-edit"></use></svg>
                    </button>
                    <button class="kb-action-btn" title="删除"
                        onclick="event.stopPropagation();deleteKB('${kb.kb_id}','${escAttr(kb.name)}')">
                        <svg class="icon"><use href="#icon-trash"></use></svg>
                    </button>
                </div>
            </div>
        `).join('');
    } catch (e) { console.error('loadKBList error', e); }
}

async function selectKB(kbId, kbName) {
    currentKbId = kbId;
    currentKbName = kbName;
    document.getElementById('welcomeView').style.display = 'none';
    document.getElementById('kbView').style.display = 'flex';
    document.getElementById('topbarTitle').textContent = kbName;
    document.querySelectorAll('.kb-item').forEach(el => el.classList.remove('active'));
    const item = document.getElementById(`kbItem_${kbId}`);
    if (item) item.classList.add('active');
    resetUploadZone();
    loadStats();
    loadDocuments();
    await loadChatHistory();
    document.getElementById('searchResults').innerHTML = '';
}

async function loadStats() {
    if (!currentKbId) return;
    try {
        const res = await fetch(`${API}/stats?kb_id=${currentKbId}`);
        const data = await res.json();
        document.getElementById('badgeDocs').textContent = `${data.total_documents} 文档`;
        document.getElementById('badgeVecs').textContent = `${data.total_vectors} 向量`;
    } catch (e) {}
}

// ══════════════════════════════
// 文档总结
// ══════════════════════════════
async function summarizeDoc(docId, docName) {
    document.getElementById('summaryModalTitle').textContent = `总结：${docName}`;
    document.getElementById('summaryMeta').innerHTML = '';
    document.getElementById('summaryContent').innerHTML = `
        <div class="summary-loading">
            <div class="dots"><span></span><span></span><span></span></div>
            正在均匀采样并分析文档，请稍候...
        </div>`;
    document.getElementById('summaryModal').classList.add('open');

    try {
        const res = await fetch(`${API}/summarize/${docId}?kb_id=${currentKbId}`);
        const data = await res.json();
        if (!data.success) {
            document.getElementById('summaryContent').innerHTML = `<p style="color:var(--red)">总结失败：${esc(data.detail || '未知错误')}</p>`;
            return;
        }
        document.getElementById('summaryMeta').innerHTML = `
            <span>共 ${data.total_chunks} 个分块</span>
            <span>采样 ${data.sampled_chunks} 块</span>
            <span style="color:var(--green)">均匀覆盖全文</span>
            ${data.cached ? '<span style="color:var(--accent)">已缓存</span>' : ''}
        `;
        document.getElementById('summaryContent').innerHTML = renderSummaryMarkdown(data.summary);
    } catch (e) {
        document.getElementById('summaryContent').innerHTML = `<p style="color:var(--red)">请求失败：${esc(e.message)}</p>`;
    }
}

function renderSummaryMarkdown(text) {
    const lines = text.split('\n');
    let html = '';
    let inList = false;
    for (const line of lines) {
        const trimmed = line.trim();
        if (trimmed.startsWith('## ')) {
            if (inList) { html += '</ul>'; inList = false; }
            html += `<h2>${esc(trimmed.slice(3))}</h2>`;
        } else if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
            if (!inList) { html += '<ul>'; inList = true; }
            html += `<li>${esc(trimmed.slice(2))}</li>`;
        } else if (trimmed === '---') {
            if (inList) { html += '</ul>'; inList = false; }
            html += '<hr>';
        } else if (trimmed === '') {
            if (inList) { html += '</ul>'; inList = false; }
        } else {
            if (inList) { html += '</ul>'; inList = false; }
            html += `<p>${esc(trimmed)}</p>`;
        }
    }
    if (inList) html += '</ul>';
    return html;
}

function closeSummaryModal() {
    document.getElementById('summaryModal').classList.remove('open');
}

// ══════════════════════════════
// 对话历史
// ══════════════════════════════
async function loadChatHistory() {
    const chat = document.getElementById('qaChat');
    chat.innerHTML = '<div class="loading-text">加载对话历史...</div>';
    try {
        const res = await fetch(`${API}/chat_history?kb_id=${currentKbId}`);
        const data = await res.json();
        if (!data.history || data.history.length === 0) {
            chat.innerHTML = emptyChat(); return;
        }
        chat.innerHTML = '';
        for (let i = 0; i < data.history.length; i++) {
            const msg = data.history[i];
            if (msg.role === 'user') {
                chat.innerHTML += `<div class="bubble-user">${esc(msg.content)}</div>`;
            } else {
                chat.innerHTML += renderAIBubble(msg.content, msg.sources, 'hist_' + i);
            }
        }
        chat.scrollTop = chat.scrollHeight;
    } catch (e) {
        chat.innerHTML = emptyChat();
    }
}

function emptyChat() {
    return '<div class="qa-empty">向 AI 提问，它将基于本知识库回答<br><small style="color:var(--text-muted)">Enter 发送 · Shift+Enter 换行 · 已开启多轮记忆</small></div>';
}

function renderAIBubble(content, sources, id) {
    const sourcesHtml = sources && sources.length > 0 ? `
        <div class="sources-wrap" id="sw_${id}">
            <div class="sources-toggle" onclick="document.getElementById('sw_${id}').classList.toggle('open')">
                <span class="arrow">▶</span> 参考来源（${sources.length} 个分块）
            </div>
            <div class="sources-list">
                ${sources.map(s => `
                    <div class="source-item" style="cursor:pointer" onclick="openReaderAt('${s.document_id}', ${s.chunk_index})">
                        <div class="source-header">
                            <span class="source-name">${esc(s.document_name)} · 块 #${s.chunk_index+1}</span>
                            <span class="source-sim">相似度 ${s.similarity}%</span>
                        </div>
                        <div class="source-preview">${esc(s.content)}</div>
                    </div>
                `).join('')}
            </div>
        </div>` : '';
    return `
        <div class="bubble-ai">
            <div class="bubble-label">
                <svg class="icon" style="color:var(--accent)"><use href="#icon-chat"></use></svg>
                DeepSeek
            </div>
            <div class="bubble-ai-inner">${esc(content)}</div>
            ${sourcesHtml}
        </div>`;
}

async function clearChat() {
    if (!currentKbId) return;
    try { await fetch(`${API}/chat_history?kb_id=${currentKbId}`, { method: 'DELETE' }); } catch (e) {}
    document.getElementById('qaChat').innerHTML = emptyChat();
}

// ══════════════════════════════
// KB Dialog
// ══════════════════════════════
function openNewKBDialog() {
    dialogMode = 'create';
    document.getElementById('dialogTitle').textContent = '新建知识库';
    document.getElementById('dialogInput').value = '';
    document.getElementById('kbDialog').classList.add('open');
    setTimeout(() => document.getElementById('dialogInput').focus(), 100);
}

function openRenameDialog(kbId, kbName) {
    dialogMode = 'rename';
    renameTargetId = kbId;
    document.getElementById('dialogTitle').textContent = '重命名知识库';
    document.getElementById('dialogInput').value = kbName;
    document.getElementById('kbDialog').classList.add('open');
    setTimeout(() => { const i = document.getElementById('dialogInput'); i.focus(); i.select(); }, 100);
}

function closeKBDialog() { document.getElementById('kbDialog').classList.remove('open'); }

async function confirmKBDialog() {
    const name = document.getElementById('dialogInput').value.trim();
    if (!name) { document.getElementById('dialogInput').focus(); return; }
    if (dialogMode === 'create') {
        try {
            const res = await fetch(`${API}/kb`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name })
            });
            const data = await res.json();
            closeKBDialog();
            await loadKBList();
            selectKB(data.kb_id, data.name);
        } catch (e) { alert('创建失败: ' + e.message); }
    } else {
        try {
            await fetch(`${API}/kb/${renameTargetId}`, {
                method: 'PATCH', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name })
            });
            closeKBDialog();
            if (currentKbId === renameTargetId) {
                currentKbName = name;
                document.getElementById('topbarTitle').textContent = name;
            }
            await loadKBList();
        } catch (e) { alert('重命名失败: ' + e.message); }
    }
}

async function deleteKB(kbId, kbName) {
    if (!confirm(`确定删除知识库「${kbName}」？\n其中所有文档和向量将被永久删除。`)) return;
    try {
        const res = await fetch(`${API}/kb/${kbId}`, { method: 'DELETE' });
        const data = await res.json();
        if (!data.success) { alert('删除失败: ' + (data.detail || '未知错误')); return; }
        if (currentKbId === kbId) {
            currentKbId = null;
            document.getElementById('kbView').style.display = 'none';
            document.getElementById('welcomeView').style.display = 'flex';
        }
        await loadKBList();
    } catch (e) { alert('删除失败: ' + e.message); }
}

// ══════════════════════════════
// 上传区
// ══════════════════════════════
function resetUploadZone() {
    document.getElementById('uploadLabel').innerHTML = '拖放或点击选择文件 <small style="opacity:0.5">TXT · PDF · DOCX</small>';
    document.getElementById('fileInput').value = '';
    document.getElementById('uploadResult').style.display = 'none';
}

function onFileSelected() {
    const fi = document.getElementById('fileInput');
    if (fi && fi.files[0]) {
        document.getElementById('uploadLabel').innerHTML = `${esc(fi.files[0].name)} <small style="opacity:0.5">已选择</small>`;
    }
}

const uploadZone = document.getElementById('uploadZone');
uploadZone.addEventListener('click', () => document.getElementById('fileInput').click());
uploadZone.addEventListener('dragover', e => { e.preventDefault(); uploadZone.classList.add('dragover'); });
uploadZone.addEventListener('dragleave', () => uploadZone.classList.remove('dragover'));
uploadZone.addEventListener('drop', e => {
    e.preventDefault(); uploadZone.classList.remove('dragover');
    document.getElementById('fileInput').files = e.dataTransfer.files;
    onFileSelected(); uploadFile();
});
document.getElementById('fileInput').addEventListener('change', onFileSelected);

async function uploadFile() {
    if (!currentKbId) { alert('请先选择知识库'); return; }
    const fi = document.getElementById('fileInput');
    const file = fi ? fi.files[0] : null;
    if (!file) { alert('请选择文件'); return; }
    const chunkSize = parseInt(document.getElementById('chunkSize').value);
    const chunkOverlap = parseInt(document.getElementById('chunkOverlap').value);
    const formData = new FormData();
    formData.append('file', file);
    const pw = document.getElementById('progressWrap');
    const fill = document.getElementById('progressFill');
    const lbl = document.getElementById('progressLabel');
    pw.style.display = 'block'; fill.style.width = '30%'; lbl.textContent = '正在分块...';
    try {
        const res = await fetch(`${API}/upload?kb_id=${currentKbId}&chunk_size=${chunkSize}&chunk_overlap=${chunkOverlap}`, { method: 'POST', body: formData });
        fill.style.width = '70%'; lbl.textContent = '正在向量化...';
        const data = await res.json();
        fill.style.width = '100%'; lbl.textContent = '';
        const result = document.getElementById('uploadResult');
        if (data.success) {
            result.className = 'upload-result success';
            result.innerHTML = `上传成功：<strong>${esc(data.document_name)}</strong>　分块 ${data.total_chunks} · 向量 ${data.vectorized_chunks}`;
            result.style.display = 'block';
            loadDocuments(); loadStats();
        } else {
            result.className = 'upload-result error';
            result.textContent = '上传失败：' + (data.detail || '未知错误');
            result.style.display = 'block';
        }
    } catch (e) {
        const result = document.getElementById('uploadResult');
        result.className = 'upload-result error';
        result.textContent = '上传失败：' + e.message;
        result.style.display = 'block';
    }
    setTimeout(() => { pw.style.display = 'none'; fill.style.width = '0%'; }, 1500);
}

async function loadDocuments() {
    if (!currentKbId) return;
    try {
        const res = await fetch(`${API}/documents?kb_id=${currentKbId}`);
        const data = await res.json();
        const list = document.getElementById('docList');
        if (!data.documents || data.documents.length === 0) {
            list.innerHTML = '<div class="doc-empty">暂无文档，上传一个试试</div>'; return;
        }
        list.innerHTML = data.documents.map(doc => `
            <div class="doc-item">
                <svg class="icon doc-icon"><use href="#icon-doc"></use></svg>
                <div class="doc-info" onclick="openReader('${doc.document_id}')">
                    <div class="doc-name">${esc(doc.document_name)}</div>
                    <div class="doc-meta">
                        <span class="doc-badge doc-badge-chunk">分块 ${doc.total_chunks}</span>
                        <span class="doc-badge doc-badge-vec">已向量化</span>
                        <span>${new Date(doc.created_at).toLocaleDateString()}</span>
                    </div>
                </div>
                <div class="doc-actions">
 <button class="btn-doc-action summarize" title="生成文档摘要"
        onclick="summarizeDoc('${doc.document_id}', '${escAttr(doc.document_name)}')">
        <svg class="icon" style="width:14px;height:14px"><use href="#icon-summary"></use></svg>
        总结
    </button>
    <button class="btn-doc-action podcast" title="生成双人对话播客"
        onclick="openPodcastModal('${doc.document_id}', '${escAttr(doc.document_name)}')">
        <svg class="icon" style="width:14px;height:14px"><use href="#icon-podcast"></use></svg>
        播客
    </button>
    <button class="btn-doc-action delete" title="删除该文档"
        onclick="deleteDoc('${doc.document_id}', '${escAttr(doc.document_name)}')">
        <svg class="icon" style="width:14px;height:14px"><use href="#icon-trash"></use></svg>
        删除
    </button>
</div>
        `).join('');
    } catch (e) {}
}

async function deleteDoc(docId, docName) {
    if (!confirm(`删除文档「${docName}」？`)) return;
    try {
        await fetch(`${API}/documents/${docId}?kb_id=${currentKbId}`, { method: 'DELETE' });
        loadDocuments(); loadStats();
    } catch (e) { alert('删除失败: ' + e.message); }
}

async function viewChunks(docId, docName) {
    try {
        const res = await fetch(`${API}/chunks/${docId}?kb_id=${currentKbId}`);
        const data = await res.json();
        document.getElementById('chunkModalTitle').textContent = `${docName} · ${data.total_chunks} 个分块`;
        document.getElementById('chunkModalBody').innerHTML = data.chunks.map(c => `
            <div class="chunk-card">
                <div class="chunk-head">
                    <strong>分块 #${c.chunk_index + 1}</strong>
                    <span style="color:var(--text-muted);font-family:var(--font-mono)">${c.tokens_count} 字符</span>
                </div>
                <div class="chunk-text">${esc(c.content)}</div>
            </div>
        `).join('');
        document.getElementById('chunkModal').classList.add('open');
    } catch (e) { alert('获取分块失败: ' + e.message); }
}

function closeChunkModal() { document.getElementById('chunkModal').classList.remove('open'); }

// ══════════════════════════════
// 搜索
// ══════════════════════════════
function switchSearchTab(tab) {
    currentSearchTab = tab;
    document.getElementById('tabKw').classList.toggle('active', tab === 'kw');
    document.getElementById('tabVec').classList.toggle('active', tab === 'vec');
    document.getElementById('searchHint').textContent = tab === 'vec' ? '语义相似度搜索，找到意思相近的内容' : '精确匹配关键词';
    document.getElementById('searchResults').innerHTML = '';
}

async function doSearch() {
    if (!currentKbId) { alert('请先选择知识库'); return; }
    const q = document.getElementById('searchInput').value.trim();
    if (!q) return;
    const results = document.getElementById('searchResults');
    results.innerHTML = '<div class="loading-text">搜索中...</div>';
    try {
        if (currentSearchTab === 'kw') {
            const res = await fetch(`${API}/search?kb_id=${currentKbId}&q=${encodeURIComponent(q)}`);
            const data = await res.json();
            if (!data.results || data.results.length === 0) { results.innerHTML = '<div class="loading-text">没有找到结果</div>'; return; }
            results.innerHTML = data.results.map(r => `
                <div class="result-item" style="cursor:pointer" onclick="openReaderAt('${r.document_id}', ${r.start_char || 0})">
                    <div class="result-item-header">
                        <span class="result-doc-name">${esc(r.document_name)}</span>
                        <span style="font-size:11px;color:var(--text-muted);font-family:var(--font-mono)">块 #${r.chunk_index+1}</span>
                    </div>
                    <div class="result-content">${esc(r.matched_text)}</div>
                </div>
            `).join('');
        } else {
            const res = await fetch(`${API}/vector_search?kb_id=${currentKbId}&q=${encodeURIComponent(q)}&top_k=8`);
            const data = await res.json();
            if (!data.results || data.results.length === 0) { results.innerHTML = '<div class="loading-text">没有找到相关内容</div>'; return; }
            results.innerHTML = data.results.map(r => {
                const sim = r.distance !== null ? Math.round((1 - r.distance) * 100) : null;
                return `
                <div class="result-item vec-result" style="cursor:pointer" onclick="openReaderAt('${r.document_id}', ${r.chunk_index})">
                    <div class="result-item-header">
                        <span class="result-doc-name">${esc(r.document_name)}</span>
                        <span style="font-size:11px;color:var(--text-muted);font-family:var(--font-mono)">块 #${r.chunk_index+1}</span>
                    </div>
                    ${sim !== null ? `<div class="sim-bar-wrap"><div class="sim-bar"><div class="sim-fill" style="width:${Math.max(0,sim)}%"></div></div><span class="sim-score">相似度 ${sim}%</span></div>` : ''}
                    <div class="result-content">${esc(r.content.slice(0,200))}${r.content.length>200?'...':''}</div>
                </div>`;
            }).join('');
        }
    } catch (e) { results.innerHTML = `<div class="loading-text">搜索失败: ${e.message}</div>`; }
}

function autoResize(el) {
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 140) + 'px';
}

// ══════════════════════════════
// 流式问答
// ══════════════════════════════
async function sendQuestion() {
    if (!currentKbId) { alert('请先选择知识库'); return; }
    if (isStreaming) return;

    const input = document.getElementById('qaInput');
    const question = input.value.trim();
    if (!question) return;

    const chat = document.getElementById('qaChat');
    const sendBtn = document.getElementById('qaSendBtn');
    const empty = chat.querySelector('.qa-empty');
    if (empty) empty.remove();

    chat.innerHTML += `<div class="bubble-user">${esc(question)}</div>`;

    const tid = 'ai_' + Date.now();
    chat.innerHTML += `
        <div class="bubble-ai" id="${tid}">
            <div class="bubble-label">
                <svg class="icon" style="color:var(--accent)"><use href="#icon-chat"></use></svg>
                DeepSeek
            </div>
            <div class="bubble-ai-inner" id="${tid}_inner">
                <div class="thinking"><div class="dots"><span></span><span></span><span></span></div> 正在检索文档...</div>
            </div>
        </div>`;
    chat.scrollTop = chat.scrollHeight;

    input.value = '';
    input.style.height = 'auto';
    sendBtn.disabled = true;
    isStreaming = true;

    let sources = [];
    let fullAnswer = '';
    let innerEl = document.getElementById(`${tid}_inner`);
    let firstDelta = true;

    try {
        const res = await fetch(`${API}/qa`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question, kb_id: currentKbId })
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

                if (evt.type === 'sources') {
                    sources = evt.sources || [];
                } else if (evt.type === 'delta') {
                    if (firstDelta) { innerEl.innerHTML = ''; firstDelta = false; }
                    fullAnswer += evt.text;
                    const splitIdx = fullAnswer.indexOf('===SUGGEST===');
                    const displayText = splitIdx !== -1 ? fullAnswer.slice(0, splitIdx) : fullAnswer;
                    innerEl.innerHTML = esc(displayText) + '<span class="streaming-cursor"></span>';
                    chat.scrollTop = chat.scrollHeight;
                } else if (evt.type === 'done') {
                    const splitIdx = fullAnswer.indexOf('===SUGGEST===');
                    const cleanAnswer = splitIdx !== -1 ? fullAnswer.slice(0, splitIdx).trim() : fullAnswer;
                    const suggestPart = splitIdx !== -1 ? fullAnswer.slice(splitIdx + 13).trim() : '';

                    innerEl.innerHTML = esc(cleanAnswer);

                    // 渲染来源
                    if (sources.length > 0) {
                        const sourcesHtml = `
                            <div class="sources-wrap" id="sw_${tid}">
                                <div class="sources-toggle" onclick="document.getElementById('sw_${tid}').classList.toggle('open')">
                                    <span class="arrow">▶</span> 参考来源（${sources.length} 个分块）
                                </div>
                                <div class="sources-list">
                                    ${sources.map(s => `
                                        <div class="source-item" style="cursor:pointer" onclick="openReaderAt('${s.document_id}', ${s.chunk_index})">
                                            <div class="source-header">
                                                <span class="source-name">${esc(s.document_name)} · 块 #${s.chunk_index+1}</span>
                                                <span class="source-sim">相似度 ${s.similarity}%</span>
                                            </div>
                                            <div class="source-preview">${esc(s.content)}</div>
                                        </div>
                                    `).join('')}
                                </div>
                            </div>`;
                        document.getElementById(tid).innerHTML += sourcesHtml;
                    }

                    // 渲染建议问题
                    if (suggestPart) {
                        const questions = suggestPart.split('\n').map(q => q.trim()).filter(q => q).slice(0, 3);
                        if (questions.length > 0) {
                            const bubble = document.getElementById(tid);
                            const div = document.createElement('div');
                            div.className = 'suggest-followup';
                            div.innerHTML = `<div class="suggest-followup-list">
                                ${questions.map(q => `
                                    <button class="suggest-followup-btn" onclick="useFollowup('${escAttr(q)}')">${esc(q)}</button>
                                `).join('')}
                            </div>`;
                            bubble.appendChild(div);
                        }
                    }
                } else if (evt.type === 'error') {
                    innerEl.innerHTML = `<span style="color:var(--red)">${esc(evt.message || '请求失败')}</span>`;
                }
            }
        }
    } catch (e) {
        if (innerEl) innerEl.innerHTML = `<span style="color:var(--red)">请求失败：${esc(e.message)}</span>`;
    }

    sendBtn.disabled = false;
    isStreaming = false;
    chat.scrollTop = chat.scrollHeight;
}

function useFollowup(question) {
    const input = document.getElementById('qaInput');
    input.value = question;
    autoResize(input);
    sendQuestion();
}

// ══════════════════════════════
// 阅读器跳转
// ══════════════════════════════
function openReader(docId) {
    window.open(`/reader?kb_id=${currentKbId}&doc_id=${docId}`, '_blank');
}

function openReaderAt(docId, chunkIndex) {
    window.open(`/reader?kb_id=${currentKbId}&doc_id=${docId}&chunk=${chunkIndex}`, '_blank');
}

// ══════════════════════════════
// 工具函数
// ══════════════════════════════
function esc(text) { const d = document.createElement('div'); d.textContent = String(text); return d.innerHTML; }
function escAttr(text) { return String(text).replace(/'/g, "\\'").replace(/"/g, '&quot;'); }

// ══════════════════════════════
// 事件绑定 & 初始化
// ══════════════════════════════
document.getElementById('qaInput').addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendQuestion(); }
});
document.getElementById('searchInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') doSearch();
});
document.getElementById('dialogInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') confirmKBDialog();
    if (e.key === 'Escape') closeKBDialog();
});

// ══════════════════════════════
// 播客功能
// ══════════════════════════════
let currentPodcastDocId = '';
let currentPodcastDocName = '';

async function openPodcastModal(docId, docName) {
    currentPodcastDocId = docId;
    currentPodcastDocName = docName;
    document.getElementById('podcastModalTitle').textContent = `播客：${docName}`;
    document.getElementById('podcastModal').classList.add('open');
    renderPodcastLoading();

    try {
        const res = await fetch(`/api/podcast/${docId}?kb_id=${currentKbId}`);
        const data = await res.json();
        if (data.cached) {
            renderPodcastPlayer(data, docId);
        } else {
            renderPodcastGenerate();
        }
    } catch (e) {
        renderPodcastGenerate();
    }
}

function closePodcastModal() {
    document.getElementById('podcastModal').classList.remove('open');
}

function renderPodcastLoading() {
    document.getElementById('podcastModalBody').innerHTML = `
        <div class="podcast-status">
            <div class="podcast-generating">
                <div class="dots"><span></span><span></span><span></span></div>
                加载中...
            </div>
        </div>`;
}

function renderPodcastGenerate() {
    document.getElementById('podcastModalBody').innerHTML = `
        <div class="podcast-status">
            <p style="font-size:13px;color:var(--text-secondary);line-height:1.7">
                基于文档内容生成双人对话播客，由 DeepSeek 编写脚本，SiliconFlow TTS 合成音频。<br>
                <small style="color:var(--text-muted)">生成时间约 1-3 分钟，生成后自动缓存。</small>
            </p>
            <div class="param-group" style="margin-top:4px">
                <label>语速</label>
                <select id="podcastSpeedSelect" style="width:100%;background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.03);border-radius:var(--radius-sm);padding:7px 10px;color:var(--text-primary);font-family:var(--font-main);font-size:12px;">
                    <option value="0.85">慢速 (0.85x)</option>
                    <option value="1.0" selected>正常 (1.0x)</option>
                    <option value="1.15">稍快 (1.15x)</option>
                    <option value="1.3">快速 (1.3x)</option>
                </select>
            </div>
<button class="btn-podcast-generate" onclick="generatePodcast()">
    <svg class="icon" style="width:16px;height:16px"><use href="#icon-podcast"></use></svg>
    开始生成播客
</button>
        </div>`;
}

function renderPodcastGenerating() {
    document.getElementById('podcastModalBody').innerHTML = `
        <div class="podcast-status">
            <div class="podcast-generating">
                <div class="dots"><span></span><span></span><span></span></div>
                正在生成播客，请耐心等待...<br>
                <small>DeepSeek 正在编写对话脚本，TTS 正在合成音频</small>
            </div>
        </div>`;
}

function renderPodcastPlayer(data, docId) {
    const downloadUrl = `/api/podcast/${docId}/download?kb_id=${currentKbId}`;
    document.getElementById('podcastModalBody').innerHTML = `
        <div class="podcast-status">
            <div class="podcast-info">
                <span>共 ${data.total_lines || '-'} 行对话</span>
                ${data.cached ? '<span style="color:var(--accent)">已缓存</span>' : ''}
            </div>
            <div class="podcast-player">
                <audio controls src="${downloadUrl}"></audio>
            </div>
            <a href="${downloadUrl}" download>
                <button class="btn-podcast-download">⬇ 下载 MP3</button>
            </a>
            <button class="btn-podcast-delete" onclick="deletePodcast('${docId}')">删除缓存重新生成</button>
        </div>`;
}


async function generatePodcast() {
    const speedSelect = document.getElementById('podcastSpeedSelect');
    const speed = speedSelect ? speedSelect.value : '1.0';
    renderPodcastGenerating();
    try {
        const res = await fetch(`/api/podcast/${currentPodcastDocId}?kb_id=${currentKbId}&speed=${speed}`, {
            method: 'POST'
        });
        const data = await res.json();
        if (!data.success) {
            document.getElementById('podcastModalBody').innerHTML = `
                <div class="podcast-status">
                    <p style="color:var(--red);font-size:13px">生成失败：${esc(data.detail || '未知错误')}</p>
                    <button class="btn-podcast-generate" onclick="renderPodcastGenerate()">重试</button>
                </div>`;
            return;
        }
        renderPodcastPlayer(data, currentPodcastDocId);
    } catch (e) {
        document.getElementById('podcastModalBody').innerHTML = `
            <div class="podcast-status">
                <p style="color:var(--red);font-size:13px">请求失败：${esc(e.message)}</p>
                <button class="btn-podcast-generate" onclick="renderPodcastGenerate()">重试</button>
            </div>`;
    }
}

async function deletePodcast(docId) {
    if (!confirm('删除播客缓存后需要重新生成，确定吗？')) return;
    try {
        await fetch(`/api/podcast/${docId}?kb_id=${currentKbId}`, { method: 'DELETE' });
        renderPodcastGenerate();
    } catch (e) {
        alert('删除失败: ' + e.message);
    }
}
loadKBList();