/* 数学保研营 · 前端逻辑（无构建步骤，原生 JS）
   两种运行模式：由 FastAPI 提供时走 api/*（筛选在服务端）；静态托管（GitHub Pages 等）时读 data.json 在前端筛选。 */
(() => {
  const CATS = [['', '全部'], ['camp', '夏令营·学术营'], ['tuimian', '推免·预推免'], ['phd', '直博·博士'], ['kaoyan', '考研·硕士'], ['other', '其他招生']];
  const CAT_LABEL = Object.fromEntries(CATS);
  const STAGE_LABEL = {result: '结果公示', attend: '参营须知'};
  const RANGES = [[0, '全部时间'], [30, '近30天'], [365, '近一年']];
  const PALETTE = ['#4f46e5', '#0891b2', '#059669', '#d97706', '#db2777', '#7c3aed', '#dc2626', '#0d9488', '#ca8a04', '#2563eb'];
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const safeUrl = (u) => /^https?:\/\//i.test(u || '') ? u : '#';
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const state = {category: '', school: '', q: '', days: 0, mode: 'api', static: null, running: false, counts: {}, meta: null};

  const fmtDate = (d) => d ? d.slice(5, 7) + '-' + d.slice(8, 10) : '日期未知';
  const fmtTime = (t) => t ? t.slice(5, 16).replace('T', ' ') : '尚未抓取';

  function deadlineInfo(d) {
    if (!d) return null;
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const end = new Date(d + 'T00:00:00');
    const diff = Math.round((end - today) / 86400000);
    if (diff < 0) return {text: `已于 ${fmtDate(d)} 截止`, cls: 'over'};
    if (diff === 0) return {text: `今天截止（${fmtDate(d)}）`, cls: 'urgent'};
    return {text: `距截止 ${diff} 天（${fmtDate(d)}）`, cls: diff <= 5 ? 'urgent' : diff <= 14 ? 'soon' : ''};
  }

  function colorOf(name) {
    let h = 0;
    for (const ch of name || '') h = (h * 31 + ch.codePointAt(0)) >>> 0;
    return PALETTE[h % PALETTE.length];
  }

  function card(n) {
    const dl = deadlineInfo(n.deadline);
    const short = n.short || (n.school || '').replace(/大学|学院|科学|系/g, '').slice(0, 3) || '校';
    return `<a class="card" href="${esc(safeUrl(n.url))}" target="_blank" rel="noopener noreferrer">
      <div class="badge" style="background:${colorOf(n.school)}">${esc(short)}</div>
      <div class="card-body">
        <p class="title">${esc(n.title)}</p>
        <div class="meta">
          <span>${esc(n.school || '')}</span><span>·</span><span>${esc(fmtDate(n.pub_date))}</span>
          <span class="tag">${esc(CAT_LABEL[n.category] || '招生')}</span>
          ${STAGE_LABEL[n.stage] ? `<span class="tag stage">${STAGE_LABEL[n.stage]}</span>` : ''}
          ${n.fresh ? '<span class="tag new">新</span>' : ''}
        </div>
        ${dl ? `<span class="deadline ${dl.cls}">${esc(dl.text)}</span>` : ''}
        ${n.summary ? `<p class="summary">${esc(n.summary)}</p>` : ''}
      </div></a>`;
  }

  function render(items) {
    $('list').innerHTML = items.map(card).join('');
    $('empty').hidden = items.length > 0;
    $('empty-text').textContent = state.running ? '正在抓取，稍候片刻…'
      : (items.length ? '' : (state.counts[''] ? '没有匹配的通知，换个筛选条件试试' : '还没有收录任何通知'));
  }

  function renderChips() {
    $('cats').innerHTML = CATS.map(([k, label]) =>
      `<button class="chip" data-cat="${k}">${label} <span class="n"></span></button>`).join('');
    $('ranges').innerHTML = RANGES.map(([k, label]) => `<button class="chip" data-days="${k}">${label}</button>`).join('');
    updateChips();
  }

  // 就地更新选中态与计数（不重建，保留分类行的横向滚动位置）
  function updateChips() {
    for (const b of document.querySelectorAll('#cats .chip')) {
      b.classList.toggle('on', b.dataset.cat === state.category);
      b.querySelector('.n').textContent = state.counts[b.dataset.cat] ?? '';
    }
    for (const b of document.querySelectorAll('#ranges .chip')) {
      b.classList.toggle('on', Number(b.dataset.days) === state.days);
    }
  }

  // 学校下拉：保持当前选择；该学校已无通知时回到"全部"
  function renderSchools(schools) {
    const names = schools.map((s) => s.school);
    if (state.school && !names.includes(state.school)) state.school = '';
    $('school').innerHTML = '<option value="">全部学校</option>' + schools.map((s) =>
      `<option value="${esc(s.school)}" ${s.school === state.school ? 'selected' : ''}>${esc(s.school)}（${s.n}）</option>`).join('');
  }

  async function api(path) {
    const r = await fetch(path, {cache: 'no-store'});
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  }

  function matches(n) {
    const q = state.q.trim().toLowerCase();
    const since = state.days ? Date.now() - state.days * 86400000 : 0;
    return (!state.category || n.category === state.category)
      && (!state.school || n.school === state.school)
      && (!q || (n.title + n.summary + n.school).toLowerCase().includes(q))
      && (!state.days || !n.pub_date || new Date(n.pub_date) >= since);
  }

  function staticCounts() {
    const all = state.static.items;
    const scoped = all.filter((n) => !state.school || n.school === state.school);
    const counts = {};
    for (const n of scoped) counts[n.category] = (counts[n.category] || 0) + 1;
    counts[''] = scoped.length;
    return counts;
  }

  async function load() {
    try {
      if (state.mode === 'api') {
        const p = new URLSearchParams();
        if (state.category) p.set('category', state.category);
        if (state.school) p.set('school', state.school);
        if (state.q.trim()) p.set('q', state.q.trim());
        if (state.days) p.set('days', state.days);
        render((await api('api/notices?' + p)).items);
      } else {
        state.counts = staticCounts();
        render(state.static.items.filter(matches));
      }
      updateChips();
    } catch (e) {
      toast('加载失败：' + e.message);
    }
  }

  function updateSubtitle() {
    const m = state.meta;
    const updatedAt = state.mode === 'static' ? state.static?.last_crawl_at : m?.last_crawl_at;
    const schools = state.mode === 'static' ? new Set(state.static?.items.map((n) => n.school)).size : m?.schools;
    $('subtitle').textContent = `${state.counts[''] ?? 0} 条招生通知 · ${schools ?? ''}${schools ? ' 所院校 · ' : ''}更新于 ${fmtTime(updatedAt)}`;
  }

  let toastTimer;
  function toast(msg) {
    const t = $('toast');
    t.textContent = msg; t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 2800);
  }

  function setBusy(on) {
    state.running = on;
    const btn = $('refresh');
    btn.disabled = on;
    btn.classList.toggle('spin', on);
  }

  // 轮询直到抓取结束（最多 10 分钟），然后刷新数据
  async function waitAndReload() {
    const deadline = Date.now() + 10 * 60 * 1000;
    while (Date.now() < deadline) {
      await sleep(2500);
      const meta = await api('api/meta');
      if (!meta.running) { state.meta = meta; break; }
    }
    updateSubtitle();
    state.counts = state.meta.counts || {};
    updateChips();
    renderSchools((await api('api/schools')).items);
    await load();
  }

  async function refresh() {
    if (state.mode === 'static') { location.reload(); return; }
    if (state.running) { toast('正在抓取中…'); return; }
    setBusy(true);
    toast('已开始抓取，完成后自动刷新');
    try {
      const r = await fetch('api/crawl', {method: 'POST'});
      if (!r.ok && r.status !== 409) throw new Error('HTTP ' + r.status);
      await waitAndReload();
      toast('抓取完成');
    } catch (e) {
      toast('抓取失败：' + e.message);
    } finally {
      setBusy(false);
    }
  }

  async function openSheet() {
    const content = $('sheet-content');
    $('sheet').hidden = false;
    content.innerHTML = '<p class="muted">加载中…</p>';
    try {
      if (state.mode === 'static') {
        const meta = state.static.meta || {};
        content.innerHTML = `<div class="kv"><b>更新时间</b><span>${esc(fmtTime(state.static.last_crawl_at))}</span><b>来源</b><span>${meta.sources?.length ?? 0} 个</span></div>
          <p class="muted">当前为静态页面：数据在每次抓取后重新生成，点右上角按钮可重新载入。</p>
          <h3>数据来源</h3>${(meta.sources || []).map((s) => `<div class="src"><span class="name">${esc(s.name)}</span><span class="st">${esc(s.lists?.join('、') ?? '')}</span></div>`).join('')}`;
        return;
      }
      const [runs, filtered] = await Promise.all([api('api/runs'), api('api/filtered')]);
      const last = runs.runs[0];
      const srcs = last ? Object.values(last.detail).sort((a, b) => a.name.localeCompare(b.name, 'zh')) : [];
      content.innerHTML = `
        <div class="kv">
          <b>上次抓取</b><span>${esc(fmtTime(runs.last_crawl_at))}${runs.running ? ' <span class="tag">进行中</span>' : ''}</span>
          <b>下次抓取</b><span>${runs.next_crawl_at ? esc(fmtTime(runs.next_crawl_at)) : '未启用定时'}</span>
          <b>推送渠道</b><span>${runs.push_channels.length ? esc(runs.push_channels.join('、')) : '未配置（编辑 config/settings.json）'}</span>
          ${last ? `<b>上轮结果</b><span>来源 ${last.ok_sources}/${last.all_sources} 成功，新收录 ${last.relevant} 条</span>` : ''}
        </div>
        ${runs.push_channels.length ? '<p><button class="btn" id="push-test">发送测试推送</button></p>' : ''}
        <h3>来源状态</h3>
        ${srcs.map((s) => `<div class="src"><span class="name">${esc(s.name)}<span class="st"> · 栏目 ${s.lists_ok} 成功${s.lists_fail ? ` / ${s.lists_fail} 失败` : ''} · 累计收录 ${runs.totals?.[s.id] ?? 0}${s.relevant ? `（本轮新增 ${s.relevant}）` : ''}</span>${s.error ? `<span class="err">${esc(s.error)}</span>` : ''}</span><span class="st ${s.ok ? 'ok' : 'bad'}">${s.ok ? '正常' : '失败'}</span></div>`).join('')}
        ${filtered.items.length ? `<details><summary>最近被判定为"不相关"而过滤的通知（${filtered.items.length} 条）</summary>` +
          filtered.items.map((f) => `<div class="filtered-item">${esc(f.title)}<small>${esc(f.reason || '')}</small></div>`).join('') + '</details>' : ''}`;
      $('push-test')?.addEventListener('click', async (e) => {
        const b = e.target;
        b.disabled = true; b.textContent = '发送中…';
        try {
          b.textContent = (await api('api/push/test')).results.map((x) => `${x.channel} ${x.ok ? '成功' : '失败：' + (x.error || '')}`).join('；');
        } catch (err) { b.textContent = '失败：' + err.message; }
      });
    } catch (e) {
      content.innerHTML = `<p class="muted">加载失败：${esc(e.message)}</p>`;
    }
  }

  function bind() {
    $('cats').addEventListener('click', (e) => {
      const b = e.target.closest('[data-cat]');
      if (b) { state.category = b.dataset.cat; load(); }
    });
    $('ranges').addEventListener('click', (e) => {
      const b = e.target.closest('[data-days]');
      if (b) { state.days = Number(b.dataset.days); load(); }
    });
    $('school').addEventListener('change', (e) => { state.school = e.target.value; load(); });
    let qTimer;
    $('q').addEventListener('input', (e) => {
      clearTimeout(qTimer);
      qTimer = setTimeout(() => { state.q = e.target.value; load(); }, 300);
    });
    $('refresh').addEventListener('click', refresh);
    $('status-link').addEventListener('click', (e) => { e.preventDefault(); openSheet(); });
    $('sheet').addEventListener('click', (e) => { if (e.target.closest('[data-close]')) $('sheet').hidden = true; });
  }

  async function init() {
    bind();
    renderChips();
    try {
      state.mode = 'api';
      state.meta = await api('api/meta');
      state.counts = state.meta.counts || {};
      updateSubtitle();
      renderChips();
      renderSchools((await api('api/schools')).items);
      await load();
      if (state.meta.running) { setBusy(true); try { await waitAndReload(); } finally { setBusy(false); } }
    } catch {
      state.mode = 'static';
      try {
        const data = await api('data.json');
        state.static = {items: data.items || [], last_crawl_at: data.last_crawl_at, meta: data.meta || {}};
        state.counts = staticCounts();
        renderChips();
        renderSchools([...new Set(state.static.items.map((n) => n.school))].map((s) => ({school: s, n: state.static.items.filter((x) => x.school === s).length})));
        updateSubtitle();
        render(state.static.items.filter(matches));
      } catch {
        updateSubtitle();
        render([]);
        $('empty-text').textContent = '数据尚未生成';
      }
    }
  }

  init();
})();
