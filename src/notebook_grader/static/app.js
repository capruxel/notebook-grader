// Notebook Grader UI. Talks to the JSON API in server.py; never executes notebooks.
'use strict';

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

let data;                 // /api/week payload for the chosen grading week
let current = null;       // student_id being graded (null = file preview)
let currentPath = null;   // course-relative path on screen
let currentCell = 0;
let pendingG = false;
let mode = 'normal';      // vim-like: 'normal' keys navigate, 'insert' edits score/note
let request = 0;          // bumps on every navigation; stale responses are dropped

const READY = ['ready', 'inferred', 'manual'];
const STATUS = {
  manual: '人工指定',
  ready: '已對應',
  inferred: '自動判定',
  multiple: '多個 notebook，待確認',
  conflict: '學號線索衝突，待確認',
  invalid: '無法解析，待確認',
  missing: '指定的檔案不見了',
};

async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) throw Error(body.error);
  return body;
}

const post = (path, payload) => api(path, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(payload),
});

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function markdown(source) {
  let fenced = false;
  return esc(source).split('\n').map((line) => {
    if (line.startsWith('```')) { fenced = !fenced; return fenced ? '<pre>' : '</pre>'; }
    if (fenced) return line + '\n';
    const heading = line.match(/^(#{1,3})\s+(.*)/);
    if (heading) return `<h${heading[1].length}>${heading[2]}</h${heading[1].length}>`;
    if (/^[-*]\s+/.test(line)) return '<div>• ' + line.slice(2) + '</div>';
    return line ? '<div>' + line + '</div>' : '<br>';
  }).join('');
}

const student = (id = current) => data.students.find((s) => s.student_id === id);
const fileInfo = (path) => data.files.find((f) => f.path === path);
const fileName = (path) => path.split('/').pop();
const shortWeek = (week) => week.slice(0, 8);
const isReady = (s) => READY.includes(s.status);

function statusText(s) {
  if (s.status === 'unresolved') return s.files?.length ? '有檔案，待確認' : '沒有作業';
  return STATUS[s.status];
}

function lateTags(s) {
  let html = (s.evidence || []).map((reason) => `<span class="tag" title="自動判定依據">${esc(reason)}</span>`).join('');
  if (s.late) html += `<span class="tag late">補交${data.late_cap != null ? ' ≤ ' + data.late_cap : ''}</span>`;
  for (const warning of s.warnings || []) html += `<span class="tag warn">⚠ ${esc(warning)}</span>`;
  return html;
}

/* ---------- Top bar and rail ---------- */

function renderStats() {
  const ready = data.students.filter(isReady).length;
  const todo = data.students.length - ready;
  $('#stats').innerHTML = `<span><b>${data.students.length}</b>人</span><span><b>${ready}</b>已對應</span><span class="${todo ? 'todo' : ''}"><b>${todo}</b>待處理</span>`;
}

function renderStudents() {
  $('#student-count').textContent = `名冊順序，共 ${data.students.length} 人`;
  $('#students').innerHTML = data.students.map((s) => {
    const files = s.files?.length ? `<span>${s.files.length} 個檔案</span>` : '';
    const tags = (s.late ? '<span class="tag late">補交</span>' : '') + (s.warnings?.length ? '<span class="tag warn">⚠ 超過上限</span>' : '');
    return `<button class="student${s.student_id === current ? ' selected' : ''}" data-id="${esc(s.student_id)}">
      <span class="name">${esc(s.name)}</span>
      <span class="score${s.score === '' ? ' blank' : ''}">${s.score === '' ? '—' : esc(s.score)}</span>
      <span class="line"><span class="state ${isReady(s) ? 'ok' : 'todo'}">${statusText(s)}</span>${files}${tags}</span>
    </button>`;
  }).join('');
  $$('.student').forEach((button) => { button.onclick = () => selectStudent(button.dataset.id); });
}

function sourcePicker(source) {
  const options = [data.week, 'inbox', '*', ...data.weeks.filter((w) => w !== data.week)];
  const label = (w) => w === 'inbox' ? '待分派（找補交）' : w === '*' ? '所有繳交區' : w === data.week ? `${w}（目前週次）` : w;
  return `<label class="source-picker">顯示
    <select id="source-week">${options.map((w) => `<option value="${esc(w)}"${source === w ? ' selected' : ''}>${esc(label(w))}</option>`).join('')}</select>
  </label>`;
}

function bindFiles() {
  $('#source-week').onchange = renderFiles;
  $$('.file').forEach((button) => { button.onclick = () => openFile(decodeURIComponent(button.dataset.path), button.dataset.id); });
}

function fileState(f, owner) {
  if (f.reason === 'reference') return '作業說明';
  if (f.reason === 'conflict') return '學號衝突，待確認';
  if (f.reason === 'elsewhere') return '已用於 ' + f.selected_in.map(shortWeek).join('、');
  if (f.reason === 'placed') return '自動判定為 ' + shortWeek(f.placed_in);
  if (f.reason === 'late') return '標示補交，請到原週次指定';
  if (owner) return '已對應 ' + owner.name;
  if (f.assigned_id) return f.source_week !== data.week ? '其他週次，可人工指定' : '多檔或無法解析，待確認';
  return f.candidates.length ? '有線索，待確認' : '未辨識';
}

function renderFiles() {
  const previous = $('#source-week')?.value;
  const source = previous && ['*', 'inbox', ...data.weeks].includes(previous) ? previous : data.week;
  if (source === 'inbox') { renderInbox(); return; }
  const owners = new Map(data.students.filter((s) => s.path && isReady(s)).map((s) => [s.path, s]));
  const visible = data.files
    .filter((f) => source === '*' || f.source_week === source)
    .sort((a, b) => a.path.localeCompare(b.path, 'zh-Hant'));
  const groups = new Map();
  for (const f of visible) {
    const dir = f.path.split('/').slice(1, -1).join('/') || '作業說明';
    if (!groups.has(dir)) groups.set(dir, []);
    groups.get(dir).push(f);
  }
  const pending = visible.filter((f) => f.reason !== 'reference' && !owners.has(f.path)).length;
  $('#file-count').textContent = `${visible.length} 個，${pending} 個未對應`;
  $('#files').innerHTML = sourcePicker(source) + (visible.length ? '' : '<p class="rail-empty">這個繳交區沒有檔案</p>') + [...groups].map(([dir, files]) => {
    const [week, ...rest] = dir.split('/');
    return `<details class="file-group"><summary>${esc(rest.join('/') || week)} <span>${files.length}</span></summary>${files.map((f) => {
      const owner = owners.get(f.path);
      const hints = f.candidates.filter((id) => id !== f.assigned_id).map((id) => student(id)?.name || id);
      return `<button class="file" data-path="${encodeURIComponent(f.path)}" data-id="${esc(owner?.student_id || '')}">
        <span class="file-name">${esc(fileName(f.path))}</span>
        <span class="line"><span>${esc(fileState(f, owner))}</span>${hints.map((hint) => `<span class="tag">${esc(hint)}</span>`).join('')}</span>
      </button>`;
    }).join('')}</details>`;
  }).join('');
  bindFiles();
}

async function renderInbox() {
  $('#file-count').textContent = '讀取中…';
  $('#files').innerHTML = sourcePicker('inbox');
  bindFiles();
  let items;
  try {
    items = await api('/api/inbox');
  } catch (error) {
    $('#file-count').textContent = error.message;
    return;
  }
  if ($('#source-week')?.value !== 'inbox') return;
  const name = (id) => student(id)?.name || id;
  const groups = new Map();
  for (const item of items) {
    if (!groups.has(item.source_week)) groups.set(item.source_week, []);
    groups.get(item.source_week).push(item);
  }
  $('#file-count').textContent = `${items.length} 個 notebook 未使用`;
  const noReference = data.weeks.filter((w) => !data.reference_weeks.includes(w)).map(shortWeek);
  $('#files').innerHTML = sourcePicker('inbox')
    + (noReference.length ? `<p class="rail-empty">沒有作業說明的週次不會出現在建議裡：${esc(noReference.join('、'))}</p>` : '')
    + (items.length ? '' : '<p class="rail-empty">每份 notebook 都已對應週次</p>')
    + [...groups].map(([week, list]) => `<details class="file-group" open><summary>上傳於 <span>${esc(week)}</span></summary>${list.map((item) => {
      const bits = [
        item.candidates.length ? item.candidates.map((id) => `<span class="tag">${esc(name(id))}</span>`).join('') : '<span>未辨識學生</span>',
        item.late_mark ? '<span class="tag late">標示補交</span>' : '',
        item.week_marks.length ? `<span class="tag">${esc(item.week_marks.join(' '))}</span>` : '',
        item.suggestions.map((s) => `<span class="tag" title="與該週作業說明的程式相似度">像 ${esc(shortWeek(s.week))} ${Math.round(s.similarity * 100)}%</span>`).join(''),
        item.placement ? `<span class="tag" title="${esc(item.placement.evidence.join('、'))}">判定 ${esc(shortWeek(item.placement.week))}，該週已有其他檔案</span>` : '',
        item.invalid ? '<span class="state todo">無法解析</span>' : '',
      ].join('');
      return `<button class="file" data-path="${encodeURIComponent(item.path)}" data-id="">
        <span class="file-name">${esc(item.path.split('/').slice(3).join('/') || fileName(item.path))}</span>
        <span class="line">${bits}</span>
      </button>`;
    }).join('')}</details>`).join('');
  bindFiles();
  markSelection();
}

function markSelection() {
  const studentButton = $$('.student').find((b) => b.dataset.id === current);
  $$('.student').forEach((b) => b.classList.toggle('selected', b === studentButton));
  const fileButton = $$('.file').find((b) => decodeURIComponent(b.dataset.path) === currentPath);
  $$('.file').forEach((b) => b.classList.toggle('selected', b === fileButton));
  if (fileButton) fileButton.closest('details').open = true;
  requestAnimationFrame(() => [studentButton, fileButton].filter(Boolean).forEach((item) => {
    const panel = item.closest('.rail-section');
    const rect = item.getBoundingClientRect();
    const box = panel.getBoundingClientRect();
    panel.scrollTo({ top: panel.scrollTop + rect.top - box.top - panel.clientHeight / 2 + rect.height / 2, behavior: reducedMotion() ? 'auto' : 'smooth' });
  }));
}

/* ---------- Grading strip ---------- */

function deskHtml(notebook) {
  const s = student();
  const file = currentPath ? fileInfo(currentPath) : null;
  let who;
  if (s) {
    who = `<div class="who">
      <h1>${esc(s.name)} <span class="sid">${esc(s.student_id)}</span></h1>
      <div class="line"><span class="state ${isReady(s) ? 'ok' : 'todo'}">${statusText(s)}</span>${lateTags(s)}</div>
    </div>
    <div class="grade">
      <label for="score">總分</label>
      <input id="score" class="score-input" value="${esc(s.score)}" inputmode="decimal" autocomplete="off" readonly>
      <div class="actions">
        <button id="save" class="primary" type="button">儲存 <kbd>Ctrl+S</kbd></button>
        <span id="mode" class="mode"></span>
      </div>
      <span id="message" class="message" role="status"></span>
    </div>
    <label class="note"><span>備註</span><textarea id="note" rows="1" readonly>${esc(s.note)}</textarea></label>`;
  } else {
    who = `<div class="who">
      <h1 class="path">${esc(notebook.path || currentPath || '檔案')}</h1>
      <p class="hint">這個檔案還沒有對應學生；指定給學生後才能記分。</p>
    </div><div></div>`;
  }
  return `<section class="desk" id="desk">${who}${fileBar(s, file)}${relatedFiles(s)}</section>`;
}

function fileBar(s, file) {
  if (!currentPath && !s) return '';
  let html = '<div class="filebar">';
  if (currentPath) {
    const crossWeek = file && file.source_week !== data.week;
    html += `<span class="file-path" title="${esc(currentPath)}">${esc(fileName(currentPath))}</span>`;
    if (crossWeek) html += `<span class="tag">上傳於 ${esc(shortWeek(file.source_week))}，成績算在 ${esc(shortWeek(data.week))}</span>`;
  } else {
    html += '<span class="state todo">尚未選定作業，從右側檔案清單挑選</span>';
  }
  html += '<span class="spacer"></span><span class="assign">';
  const ownFile = s && s.path === currentPath && isReady(s);
  if (file && file.reason !== 'reference' && !ownFile) {
    const preset = current || (file.candidates.length === 1 ? file.candidates[0] : '');
    html += `<label>指定給 <select id="assign-student"><option value="">選擇學生</option>${data.students.map((x) => `<option value="${esc(x.student_id)}"${x.student_id === preset ? ' selected' : ''}>${esc(x.name)} ${esc(x.student_id)}</option>`).join('')}</select></label>
      <button id="assign-file" class="ghost" type="button">設為本週作業</button>`;
  }
  if (s?.selection) html += '<button id="unassign" class="link" type="button">取消指定</button>';
  if (currentPath?.toLowerCase().endsWith('.ipynb') && s) html += '<button id="diff-toggle" class="ghost" type="button">比對作業說明 <kbd>d</kbd></button>';
  return html + '</span></div>';
}

function relatedFiles(s) {
  const others = (s?.files || []).filter((path) => path !== currentPath);
  if (!others.length) return '';
  return `<div class="related">其他相關檔案${others.map((path) => `<button class="link" type="button" data-related="${encodeURIComponent(path)}" title="${esc(path)}">${esc(fileName(path))}</button>`).join('')}</div>`;
}

async function refreshWeek(updated, id) {
  data = updated;
  renderStats();
  renderStudents();
  renderFiles();
  await selectStudent(id);
}

function bindDesk() {
  $('#save')?.addEventListener('click', save);
  $('#diff-toggle')?.addEventListener('click', showDiff);
  for (const field of ['#score', '#note']) {
    $(field)?.addEventListener('mousedown', () => { if (mode !== 'insert') setMode('insert', field); });
  }
  const assign = $('#assign-file');
  if (assign) assign.onclick = async () => {
    const id = $('#assign-student').value;
    const week = data.week;
    const path = currentPath;
    const token = request;
    if (!id) { showMessage('先選擇要指定的學生', 'error'); return; }
    assign.disabled = true;
    try {
      const updated = await post('/api/selection', { week, student_id: id, path });
      if (week === data.week && token === request) await refreshWeek(updated, id);
    } catch (error) {
      if (token === request) { showMessage(error.message, 'error'); assign.disabled = false; }
    }
  };
  const unassign = $('#unassign');
  if (unassign) unassign.onclick = async () => {
    const week = data.week;
    const id = current;
    const token = request;
    unassign.disabled = true;
    try {
      const updated = await post('/api/selection', { week, student_id: id, path: '' });
      if (week === data.week && token === request) await refreshWeek(updated, id);
    } catch (error) {
      if (token === request) { showMessage(error.message, 'error'); unassign.disabled = false; }
    }
  };
  $$('[data-related]').forEach((button) => {
    button.onclick = () => {
      const path = decodeURIComponent(button.dataset.related);
      const owner = data.students.find((s) => s.path === path && isReady(s));
      openFile(path, owner?.student_id || '');
    };
  });
}

function showMessage(text, kind = '') {
  const message = $('#message');
  if (message) { message.textContent = text; message.className = `message ${kind}`; }
  else if (kind === 'error') $('#desk .hint')?.replaceChildren(text);
}

function setMode(next, focus = '#score') {
  mode = next;
  const fields = ['#score', '#note'].map((selector) => $(selector)).filter(Boolean);
  if (!fields.length) return;
  const inserting = mode === 'insert';
  fields.forEach((field, index) => {
    field.readOnly = !inserting;
    field.onkeydown = (event) => {
      if (event.key === 'Tab' && mode === 'insert') {
        event.preventDefault();
        fields[(index + (event.shiftKey ? -1 : 1) + fields.length) % fields.length].focus();
      } else if (event.key === 'Enter' && field.id === 'score') {
        save();
      }
    };
  });
  $('#mode').textContent = inserting ? '-- INSERT --' : 'i 編輯';
  $('#mode').classList.toggle('insert', inserting);
  if (inserting) {
    const target = $(focus) || fields[0];
    target.focus();
    if (target.id === 'score') target.select();
  } else {
    fields.forEach((field) => { field.setSelectionRange(0, 0); field.blur(); });
  }
}

/* ---------- Notebook and diff ---------- */

function cellHtml(cell, index) {
  const body = cell.type === 'markdown' ? `<div class="markdown">${markdown(cell.source)}</div>` : `<pre class="source">${esc(cell.source)}</pre>`;
  const outputs = cell.outputs.map((output) => {
    let html = `<pre class="output${output.kind === 'error' ? ' error' : ''}">${esc(output.text || output.plain || '')}</pre>`;
    if (output['image/png']) html += `<img class="image-output" alt="cell ${index + 1} 輸出圖" src="data:image/png;base64,${output['image/png']}">`;
    if (output['image/jpeg']) html += `<img class="image-output" alt="cell ${index + 1} 輸出圖" src="data:image/jpeg;base64,${output['image/jpeg']}">`;
    if (output['text/html']) html += `<iframe class="html-output" sandbox srcdoc="${esc(output['text/html'])}"></iframe>`;
    return html;
  }).join('');
  const kind = cell.type === 'markdown' ? 'Markdown' : cell.type === 'code' ? '程式碼' : cell.type;
  return `<article class="cell${index === 0 ? ' active' : ''}" id="cell-${index}" tabindex="-1"><div class="cell-label"><b>${index + 1}</b>${esc(kind)}</div>${body}${outputs}</article>`;
}

function contentHtml(notebook) {
  if (notebook.error) return `<div class="empty"><h2>無法解析 notebook</h2><p>${esc(notebook.error)}</p></div>`;
  if (notebook.attachment) return '<div class="empty"><h2>這是附件，無法在此預覽</h2><p>請到課程資料夾檢查原始檔案；工具不會執行或解壓縮附件。指定學生後仍可記錄本週成績。</p></div>';
  if (!notebook.cells.length) return '<div class="empty"><h2>還沒有可批改的作業</h2><p>從右側檔案清單檢查檔案，必要時指定給學生。未儲存時顯示的 0 不會寫入，已存成績會保留。</p></div>';
  return `<nav class="reader-nav" aria-label="Notebook 快捷鍵">
      <strong id="cell-state">Cell 1 / ${notebook.cells.length}</strong>
      <span class="keymap"><span><kbd>j</kbd><kbd>k</kbd> cell</span><span><kbd>gg</kbd><kbd>G</kbd> 首尾</span><span><kbd>n</kbd><kbd>p</kbd> 學生</span><span><kbd>i</kbd> 編輯分數</span><span><kbd>Ctrl+d</kbd><kbd>Ctrl+u</kbd> 捲動</span></span>
    </nav>${notebook.cells.map(cellHtml).join('')}`;
}

function render(notebook) {
  currentCell = 0;
  $('#viewer').innerHTML = `<div class="reader">${deskHtml(notebook)}<div id="content">${contentHtml(notebook)}</div></div>`;
  bindDesk();
  if (student()) setMode('normal');
}

function diffLine(line) {
  const row = document.createElement('div');
  row.className = `diff-line ${line.kind}`;
  const number = document.createElement('span');
  const source = document.createElement('span');
  number.className = 'diff-number';
  number.textContent = line.number ?? '';
  source.textContent = line.text;
  row.append(number, source);
  return row;
}

function renderDiff(diff) {
  const panel = document.createElement('section');
  panel.className = 'comparison';
  panel.innerHTML = `<div class="comparison-head"><strong>和作業說明比對</strong><span>${diff.changes ? `${diff.changes} 行不同` : '與作業說明相同'}</span></div>`;
  const scroll = document.createElement('div');
  scroll.className = 'diff-scroll';
  scroll.innerHTML = '<div class="diff-columns"><span>作業說明</span><span>學生程式</span></div>';
  for (const row of diff.rows) {
    if (row.gap) {
      const gap = document.createElement('div');
      gap.className = 'diff-gap';
      scroll.append(gap);
      continue;
    }
    const pair = document.createElement('div');
    pair.className = 'diff-row';
    pair.append(diffLine(row.reference), diffLine(row.student));
    scroll.append(pair);
  }
  if (!diff.rows.length) scroll.innerHTML = '<p class="empty">學生的程式碼和作業說明完全相同。</p>';
  panel.append(scroll);
  $('#content').replaceChildren(panel);
  const button = $('#diff-toggle');
  button.innerHTML = '返回 notebook <kbd>d</kbd>';
  button.onclick = () => openFile(currentPath, current);
}

async function showDiff() {
  const button = $('#diff-toggle');
  const token = request;
  button.disabled = true;
  try {
    const diff = await api(`/api/diff?path=${encodeURIComponent(currentPath)}&week=${encodeURIComponent(data.week)}`);
    if (token === request) renderDiff(diff);
  } catch (error) {
    if (token === request) showMessage(error.message, 'error');
  } finally {
    button.disabled = false;
  }
}

function focusCell(index) {
  const cells = $$('.cell');
  if (!cells.length) return;
  currentCell = Math.max(0, Math.min(index, cells.length - 1));
  cells.forEach((cell, i) => cell.classList.toggle('active', i === currentCell));
  $('#cell-state').textContent = `Cell ${currentCell + 1} / ${cells.length}`;
  cells[currentCell].scrollIntoView({ block: 'start', behavior: reducedMotion() ? 'auto' : 'smooth' });
}

/* ---------- Navigation ---------- */

async function openFile(path, id) {
  const token = ++request;
  current = id || null;
  currentPath = path;
  const file = fileInfo(path);
  const picker = $('#source-week');
  if (file && picker && !['*', 'inbox'].includes(picker.value) && picker.value !== file.source_week) {
    picker.value = file.source_week;
    renderFiles();
  }
  markSelection();
  try {
    const notebook = await api('/api/notebook?path=' + encodeURIComponent(path));
    if (token === request) render(notebook);
  } catch (error) {
    if (token === request) $('#viewer').innerHTML = `<div class="empty"><h2>無法開啟檔案</h2><p>${esc(error.message)}</p></div>`;
  }
}

async function selectStudent(id) {
  const s = student(id);
  if (s.path) { await openFile(s.path, id); return; }
  ++request;
  current = id;
  currentPath = null;
  markSelection();
  render({ path: '', cells: [] });
  const candidate = $$('.file').find((b) => fileInfo(decodeURIComponent(b.dataset.path))?.candidates.includes(id));
  if (candidate) { candidate.closest('details').open = true; candidate.scrollIntoView({ block: 'nearest' }); }
}

async function save() {
  if (!current) return;
  setMode('normal');
  const button = $('#save');
  const id = current;
  const week = data.week;
  const payload = { week, student_id: id, score: $('#score').value, note: $('#note').value };
  button.disabled = true;
  try {
    const result = await post('/api/score', payload);
    if (data.week !== week) return;
    Object.assign(student(id), { score: result.score, note: result.note, late: result.late, warnings: result.warnings });
    renderStudents();
    if (current === id) {
      const warning = result.warnings?.join('；');
      showMessage(warning ? `已儲存。${warning}` : '已儲存', warning ? 'warn' : '');
      const line = $('#desk .who .line');
      if (line) line.innerHTML = `<span class="state ${isReady(student(id)) ? 'ok' : 'todo'}">${statusText(student(id))}</span>${lateTags(student(id))}`;
    }
  } catch (error) {
    if (current === id && data.week === week) showMessage(error.message, 'error');
  } finally {
    button.disabled = false;
  }
}

async function load(week) {
  const token = ++request;
  const updated = await api('/api/week?week=' + encodeURIComponent(week));
  if (token !== request) return;
  data = updated;
  const first = data.students.find(isReady) || data.students[0];
  current = first?.student_id ?? null;
  currentPath = first?.path ?? null;
  const picker = $('#source-week');
  if (picker && picker.value !== 'inbox') picker.value = week;
  renderStats();
  renderStudents();
  renderFiles();
  if (current) await selectStudent(current);
}

/* ---------- Keyboard ---------- */

document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') { event.preventDefault(); setMode('normal'); return; }
  if ((event.ctrlKey || event.metaKey) && event.key === 's') { event.preventDefault(); save(); return; }
  if (event.target.matches?.('input, select, textarea')) return;
  if (event.key === 'i') { event.preventDefault(); setMode('insert'); return; }
  const plain = !event.ctrlKey && !event.metaKey && !event.altKey;
  if (event.key === 'd' && plain && mode === 'normal' && $('#diff-toggle')) { event.preventDefault(); $('#diff-toggle').click(); return; }
  const students = data?.students || [];
  const index = students.findIndex((s) => s.student_id === current);
  if (event.key === 'j') { event.preventDefault(); focusCell(currentCell + 1); }
  else if (event.key === 'k') { event.preventDefault(); focusCell(currentCell - 1); }
  else if (event.key === 'n' && index < students.length - 1) { event.preventDefault(); selectStudent(students[index + 1].student_id); }
  else if (event.key === 'p' && index > 0) { event.preventDefault(); selectStudent(students[index - 1].student_id); }
  else if (event.key === 'g' && !event.shiftKey) {
    if (pendingG) { focusCell(0); pendingG = false; } else { pendingG = true; setTimeout(() => { pendingG = false; }, 400); }
  }
  else if (event.key === 'G') focusCell(Number.MAX_SAFE_INTEGER);
  else if (event.ctrlKey && event.key === 'd') { event.preventDefault(); $('#viewer').scrollBy(0, $('#viewer').clientHeight / 2); }
  else if (event.ctrlKey && event.key === 'u') { event.preventDefault(); $('#viewer').scrollBy(0, -$('#viewer').clientHeight / 2); }
  else pendingG = false;
});

(async () => {
  const weeks = await api('/api/weeks');
  $('#week').innerHTML = weeks.map((w) => `<option>${esc(w)}</option>`).join('');
  $('#week').onchange = (event) => load(event.target.value);
  await load(weeks[0]);
})().catch((error) => { $('#viewer').innerHTML = `<div class="empty"><h2>無法載入</h2><p>${esc(error.message)}</p></div>`; });
