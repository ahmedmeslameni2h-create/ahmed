/* ====================================================
   knatri - منطق JavaScript
   ==================================================== */

const API = '/api';
let CURRENT_WS = null;
let ACTIVE_FILE = null;

/* ===== أدوات مساعدة ===== */
function $(sel, root = document) {
    return root.querySelector(sel);
}
function $$(sel, root = document) {
    return Array.from(root.querySelectorAll(sel));
}

function toast(message, type = 'info', duration = 3500) {
    let container = $('.toast-container');
    if (!container) {
        container = document.createElement('div');
        container.className = 'toast-container';
        document.body.appendChild(container);
    }
    const t = document.createElement('div');
    t.className = `toast ${type}`;
    const icons = { success: '✓', error: '✕', warning: '⚠', info: 'ℹ' };
    t.innerHTML = `<span style="font-size:18px;font-weight:bold;">${icons[type] || 'ℹ'}</span><span>${escapeHtml(message)}</span>`;
    container.appendChild(t);
    setTimeout(() => {
        t.style.opacity = '0';
        t.style.transform = 'translateX(-100%)';
        setTimeout(() => t.remove(), 300);
    }, duration);
}

function escapeHtml(text) {
    if (text == null) return '';
    const div = document.createElement('div');
    div.textContent = String(text);
    return div.innerHTML;
}

function formatSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1048576).toFixed(1) + ' MB';
}

function fileIcon(name, isDir) {
    if (isDir) return '📁';
    const ext = name.split('.').pop().toLowerCase();
    const map = {
        py: '🐍', js: '📜', ts: '📜', html: '🌐', css: '🎨',
        json: '📋', yml: '📋', yaml: '📋', toml: '📋',
        txt: '📄', md: '📝', csv: '📊', xml: '📋',
        png: '🖼️', jpg: '🖼️', jpeg: '🖼️', gif: '🖼️', svg: '🖼️',
        zip: '📦', pdf: '📕', env: '⚙️', sh: '⚙️', sql: '🗄️',
    };
    return map[ext] || '📄';
}

/* ===== منطقة الرفع (الصفحة الرئيسية) ===== */
function initUploadZone() {
    const zone = $('#uploadZone');
    const input = $('#fileInput');
    const form = $('#uploadForm');
    if (!zone || !input) return;

    zone.addEventListener('click', (e) => {
        if (e.target.tagName !== 'BUTTON') input.click();
    });

    zone.addEventListener('dragover', (e) => {
        e.preventDefault();
        zone.classList.add('dragover');
    });

    zone.addEventListener('dragleave', () => {
        zone.classList.remove('dragover');
    });

    zone.addEventListener('drop', (e) => {
        e.preventDefault();
        zone.classList.remove('dragover');
        if (e.dataTransfer.files.length) {
            input.files = e.dataTransfer.files;
            handleUpload(e.dataTransfer.files[0]);
        }
    });

    input.addEventListener('change', () => {
        if (input.files.length) handleUpload(input.files[0]);
    });

    if (form) {
        form.addEventListener('submit', (e) => {
            e.preventDefault();
            if (input.files.length) handleUpload(input.files[0]);
        });
    }
}

async function handleUpload(file) {
    const ext = file.name.split('.').pop().toLowerCase();
    if (ext !== 'py' && ext !== 'zip') {
        toast('نوع الملف غير مدعوم. الرجاء رفع ملف .py أو .zip', 'error');
        return;
    }
    if (file.size > 50 * 1024 * 1024) {
        toast('حجم الملف يتجاوز 50 ميجابايت', 'error');
        return;
    }

    const formData = new FormData();
    formData.append('file', file);

    const btn = $('#uploadBtn');
    const zoneContent = $('#uploadZoneContent');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="loader"></span> جاري الرفع...';
    }

    try {
        const res = await fetch(`${API}/upload`, {
            method: 'POST',
            body: formData,
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || 'فشل الرفع');
        }
        toast(`تم رفع "${file.name}" بنجاح`, 'success');
        // انتقل إلى صفحة مساحة العمل
        window.location.href = `/workspace/${data.workspace_id}`;
    } catch (err) {
        toast(err.message, 'error', 5000);
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '📤 رفع وتشغيل الملف';
        }
    }
}

/* ===== تحديث قائمة مساحات العمل ===== */
async function refreshWorkspaces() {
    const grid = $('#workspacesGrid');
    if (!grid) return;
    try {
        const res = await fetch(`${API}/workspaces`);
        const data = await res.json();
        renderWorkspaces(data.workspaces || []);
    } catch (err) {
        console.error(err);
    }
}

function renderWorkspaces(workspaces) {
    const grid = $('#workspacesGrid');
    const countEl = $('#wsCount');
    if (!grid) return;
    if (countEl) countEl.textContent = workspaces.length;

    if (!workspaces.length) {
        grid.innerHTML = `
            <div class="empty-state" style="grid-column:1/-1;">
                <div class="icon">📭</div>
                <h3>لا توجد مشاريع بعد</h3>
                <p>ارفع ملف Python أو ZIP لتبدأ</p>
            </div>`;
        return;
    }

    grid.innerHTML = workspaces.map(ws => `
        <div class="workspace-card">
            <div class="ws-card-header">
                <div class="ws-icon ${ws.type === 'python' ? 'python' : 'zip'}">
                    ${ws.type === 'python' ? '🐍' : '📦'}
                </div>
                <div class="ws-card-title">
                    <h4 title="${escapeHtml(ws.name)}">${escapeHtml(ws.name)}</h4>
                    <div class="meta">${escapeHtml(ws.original_filename)} · ${ws.created ? ws.created.split('T')[0] : ''}</div>
                </div>
            </div>
            <div class="ws-card-footer">
                <a href="/workspace/${ws.id}" class="btn btn-primary btn-sm">فتح ▶</a>
                <button class="btn btn-ghost btn-sm" onclick="deleteWorkspace('${ws.id}', '${escapeHtml(ws.name)}')">حذف 🗑</button>
            </div>
        </div>
    `).join('');
}

async function deleteWorkspace(id, name) {
    if (!confirm(`هل تريد حذف مشروع "${name}"؟`)) return;
    try {
        const res = await fetch(`${API}/workspace/${id}`, { method: 'DELETE' });
        if (res.ok) {
            toast('تم حذف المشروع', 'success');
            refreshWorkspaces();
        }
    } catch (err) {
        toast('فشل الحذف', 'error');
    }
}

/* ===== صفحة مساحة العمل ===== */
async function initWorkspace(wsId) {
    CURRENT_WS = wsId;
    await loadTree();
    const info = window.WS_INFO;
    if (info && info.main_file) {
        await openFile(info.main_file);
        // اضبط القائمة المنسدلة
        const select = $('#runFileSelect');
        if (select) select.value = info.main_file;
    }
}

async function loadTree() {
    const treeEl = $('#fileTree');
    if (!treeEl) return;
    treeEl.innerHTML = '<div class="loading-overlay"><span class="loader"></span></div>';
    try {
        const res = await fetch(`${API}/workspace/${CURRENT_WS}/tree`);
        const data = await res.json();
        window.WS_INFO = data.info;
        renderTree(data.tree, treeEl);
        populateRunSelect(data.tree);
    } catch (err) {
        treeEl.innerHTML = '<div class="empty-state">تعذّر تحميل الملفات</div>';
    }
}

function renderTree(tree, container, depth = 0) {
    container.innerHTML = '';
    if (!tree || !tree.length) {
        container.innerHTML = '<div style="padding:16px;color:var(--text-muted);text-align:center;font-size:13px;">لا توجد ملفات</div>';
        return;
    }
    tree.forEach(item => {
        const el = document.createElement('div');
        if (item.type === 'dir') {
            el.className = 'tree-item';
            el.innerHTML = `<span class="tree-icon">${fileIcon(item.name, true)}</span><span class="tree-name">${escapeHtml(item.name)}</span>`;
            el.addEventListener('click', () => {
                el.classList.toggle('expanded');
                const next = el.nextElementSibling;
                if (next && next.classList.contains('tree-children')) {
                    next.style.display = next.style.display === 'none' ? 'block' : 'none';
                }
            });
            container.appendChild(el);
            const childWrap = document.createElement('div');
            childWrap.className = 'tree-children';
            renderTree(item.children, childWrap, depth + 1);
            container.appendChild(childWrap);
        } else {
            el.className = 'tree-item';
            el.dataset.path = item.path;
            el.innerHTML = `<span class="tree-icon">${fileIcon(item.name, false)}</span><span class="tree-name">${escapeHtml(item.name)}</span><span style="margin-right:auto;color:var(--text-muted);font-size:11px;">${formatSize(item.size)}</span>`;
            el.addEventListener('click', () => {
                $$('.tree-item', container).forEach(t => t.classList.remove('active'));
                el.classList.add('active');
                openFile(item.path);
            });
            container.appendChild(el);
        }
    });
}

function populateRunSelect(tree) {
    const select = $('#runFileSelect');
    if (!select) return;
    select.innerHTML = '';
    const pyFiles = [];
    function collect(items) {
        if (!items) return;
        items.forEach(it => {
            if (it.type === 'file' && it.name.endsWith('.py')) {
                pyFiles.push(it.path);
            } else if (it.type === 'dir') {
                collect(it.children);
            }
        });
    }
    collect(tree);
    if (!pyFiles.length) {
        select.innerHTML = '<option value="">لا توجد ملفات Python</option>';
        return;
    }
    pyFiles.forEach(p => {
        const opt = document.createElement('option');
        opt.value = p;
        opt.textContent = p;
        select.appendChild(opt);
    });
    // اضبط الملف الرئيسي
    const info = window.WS_INFO;
    if (info && info.main_file) {
        select.value = info.main_file;
    }
}

async function openFile(path) {
    ACTIVE_FILE = path;
    const viewer = $('#codeViewer');
    const pathEl = $('#filePath');
    const downloadBtn = $('#downloadBtn');
    if (pathEl) pathEl.textContent = path;
    if (downloadBtn) downloadBtn.href = `${API}/workspace/${CURRENT_WS}/download?path=${encodeURIComponent(path)}`;
    if (!viewer) return;

    viewer.innerHTML = '<div class="loading-overlay"><span class="loader"></span> جاري التحميل...</div>';
    try {
        const res = await fetch(`${API}/workspace/${CURRENT_WS}/file?path=${encodeURIComponent(path)}`);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'تعذّر التحميل');

        if (data.is_text) {
            viewer.classList.remove('empty');
            viewer.textContent = data.content || '(ملف فارغ)';
        } else {
            viewer.classList.add('empty');
            viewer.textContent = `📂 ${data.name} — ملف ثنائي (${formatSize(data.size)})\nاستخدم زر التحميل لتنزيله.`;
        }
    } catch (err) {
        viewer.classList.add('empty');
        viewer.textContent = 'تعذّر فتح الملف: ' + err.message;
    }
}

/* ===== التشغيل ===== */
async function runCode() {
    const select = $('#runFileSelect');
    const terminal = $('#terminal');
    const statusEl = $('#runStatus');
    const exitEl = $('#exitCode');
    const runBtn = $('#runBtn');
    const installChk = $('#installReq');
    const timeoutInput = $('#timeout');

    if (!select || !terminal) return;

    const filePath = select.value;
    if (!filePath) {
        toast('لا يوجد ملف Python للتشغيل', 'warning');
        return;
    }

    const install = installChk ? installChk.checked : true;
    const timeout = timeoutInput ? parseInt(timeoutInput.value) || 60 : 60;

    // حالة التشغيل
    if (runBtn) {
        runBtn.disabled = true;
        runBtn.innerHTML = '<span class="loader"></span> جاري التشغيل...';
    }
    if (statusEl) {
        statusEl.innerHTML = '<span class="status-pill running"><span class="spinner"></span> جاري التشغيل</span>';
    }
    if (exitEl) exitEl.textContent = '';

    terminal.innerHTML = `
        <div class="terminal-line system">┌─ knatri runner</div>
        <div class="terminal-line system">├─ الملف: ${escapeHtml(filePath)}</div>
        <div class="terminal-line system">├─ تثبيت المتطلبات: ${install ? 'نعم' : 'لا'}</div>
        <div class="terminal-line system">├─ المهلة: ${timeout} ثانية</div>
        <div class="terminal-line system">└─ بدء التشغيل...</div>
        <div class="terminal-line system">&nbsp;</div>
    `;

    try {
        const url = `${API}/workspace/${CURRENT_WS}/run?path=${encodeURIComponent(filePath)}&install=${install}&timeout=${timeout}`;
        const res = await fetch(url, { method: 'POST' });
        const data = await res.json();

        let html = '';

        // سجل التثبيت
        if (data.install_log) {
            html += `<div class="terminal-line system">[تثبيت المتطلبات]</div>`;
            data.install_log.split('\n').forEach(line => {
                if (line.trim()) html += `<div class="terminal-line stdout">${escapeHtml(line)}</div>`;
            });
            html += `<div class="terminal-line system">&nbsp;</div>`;
        }

        // stdout
        if (data.stdout) {
            data.stdout.split('\n').forEach(line => {
                html += `<div class="terminal-line stdout">${escapeHtml(line) || '&nbsp;'}</div>`;
            });
        }

        // stderr (الأخطاء)
        if (data.stderr) {
            html += `<div class="terminal-line system">&nbsp;</div>`;
            html += `<div class="terminal-line system">[الأخطاء / stderr]</div>`;
            data.stderr.split('\n').forEach(line => {
                html += `<div class="terminal-line stderr">${escapeHtml(line) || '&nbsp;'}</div>`;
            });
        }

        if (!data.stdout && !data.stderr) {
            html += `<div class="terminal-line system">(لا يوجد إخراج)</div>`;
        }

        // حالة النهاية
        html += `<div class="terminal-line system">&nbsp;</div>`;
        if (data.timed_out) {
            html += `<div class="terminal-line stderr">⏱ انتهت المهلة الزمنية بعد ${timeout} ثانية</div>`;
        } else if (data.success) {
            html += `<div class="terminal-line success">✓ انتهى التشغيل بنجاح (كود الخروج: ${data.exit_code})</div>`;
        } else {
            html += `<div class="terminal-line stderr">✕ فشل التشغيل (كود الخروج: ${data.exit_code})</div>`;
        }

        terminal.innerHTML = html;
        terminal.scrollTop = terminal.scrollHeight;

        if (statusEl) {
            if (data.success) {
                statusEl.innerHTML = '<span class="status-pill success">✓ نجح</span>';
            } else {
                statusEl.innerHTML = '<span class="status-pill error">✕ فشل</span>';
            }
        }
        if (exitEl) exitEl.textContent = `كود الخروج: ${data.exit_code}`;

    } catch (err) {
        terminal.innerHTML += `<div class="terminal-line stderr">✕ خطأ في الاتصال: ${escapeHtml(err.message)}</div>`;
        if (statusEl) statusEl.innerHTML = '<span class="status-pill error">✕ خطأ</span>';
        toast('فشل التشغيل', 'error');
    } finally {
        if (runBtn) {
            runBtn.disabled = false;
            runBtn.innerHTML = '▶ تشغيل';
        }
    }
}

/* ===== مسح الطرفية ===== */
function clearTerminal() {
    const terminal = $('#terminal');
    if (terminal) {
        terminal.innerHTML = '<div class="terminal-empty">اضغط "▶ تشغيل" لتنفيذ الكود</div>';
    }
    const statusEl = $('#runStatus');
    if (statusEl) statusEl.innerHTML = '<span class="status-pill idle">في الانتظار</span>';
    const exitEl = $('#exitCode');
    if (exitEl) exitEl.textContent = '';
}

/* ===== تهيئة عامة ===== */
document.addEventListener('DOMContentLoaded', () => {
    initUploadZone();
    if ($('#workspacesGrid')) {
        refreshWorkspaces();
    }
    if (window.WORKSPACE_ID) {
        initWorkspace(window.WORKSPACE_ID);
    }
});
