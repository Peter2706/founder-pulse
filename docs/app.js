/* Founder Pulse — Editorial Intelligence Controller */

const CAT_META = {
  us_tech: { label: 'US Tech & AI', short: 'US Tech & AI' },
  munich_eu: { label: 'München & EU', short: 'München / EU' },
  economy: { label: 'Wirtschaft', short: 'Wirtschaft' },
  world: { label: 'Welt & Politik', short: 'Welt & Politik' },
};

const ICO = {
  ext: `<svg class="ext-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17 17 7"/><path d="M8 7h9v9"/></svg>`,
  copy: `<svg class="util-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="1"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/></svg>`,
  bookmark: `<svg class="util-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>`,
  check: `<svg class="util-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>`,
  chevron: `<svg class="util-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>`,
};

const STORE_KEYS = {
  theme: 'fp_theme',
  read: 'fp_read_ids',
  bookmarks: 'fp_bookmarks',
  ideas: 'fp_ideas',
  density: 'fp_density_v2',
};

const state = {
  manifest: null,
  view: 'daily',
  currentDailyDate: null,
  currentDaily: null,
  currentWeeklyId: null,
  currentWeekly: null,
  categoryFilter: 'all',
  highSignalOnly: false,
  searchQuery: '',
  density: localStorage.getItem(STORE_KEYS.density) || 'editorial',
  readIds: new Set(JSON.parse(localStorage.getItem(STORE_KEYS.read) || '[]')),
  bookmarks: JSON.parse(localStorage.getItem(STORE_KEYS.bookmarks) || '[]'),
  ideas: JSON.parse(localStorage.getItem(STORE_KEYS.ideas) || '[]'),
  charts: [],
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function showToast(msg) {
  const el = $('#toast');
  el.textContent = msg;
  el.classList.remove('hidden');
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add('hidden'), 2400);
}

async function copyText(text, toastMsg = 'Kopiert') {
  try {
    await navigator.clipboard.writeText(text);
    showToast(toastMsg);
  } catch {
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
    showToast(toastMsg);
  }
}

function saveStore() {
  localStorage.setItem(STORE_KEYS.read, JSON.stringify([...state.readIds]));
  localStorage.setItem(STORE_KEYS.bookmarks, JSON.stringify(state.bookmarks));
  localStorage.setItem(STORE_KEYS.ideas, JSON.stringify(state.ideas));
  localStorage.setItem(STORE_KEYS.density, state.density);
  updateVaultBadge();
}

function updateVaultBadge() {
  $('#vaultCountBadge').textContent = state.bookmarks.length + state.ideas.length;
}

function getStorySources(story) {
  if (Array.isArray(story.sources) && story.sources.length) return story.sources;
  if (story.source_url) return [{ name: story.source_name || 'Originalquelle', url: story.source_url }];
  return [];
}

function storyUid(story) {
  return `${state.currentDailyDate || 'd'}_${story.id}`;
}

/* ==================== THEME ==================== */
function initTheme() {
  const saved = localStorage.getItem(STORE_KEYS.theme) || 'dark';
  applyTheme(saved);
  $('#themeToggle').addEventListener('click', () => {
    const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    localStorage.setItem(STORE_KEYS.theme, next);
    if (state.view === 'daily' && state.currentDaily) renderDailyChart(state.currentDaily.chart);
    if (state.view === 'weekly' && state.currentWeekly) renderWeeklyCharts(state.currentWeekly.charts);
  });
}

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  $('#themeLabel').textContent = theme === 'dark' ? 'Paper' : 'Obsidian';
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', theme === 'dark' ? '#0B0C0E' : '#F5F2EB');
}

/* ==================== SCROLL & KEYBOARD ==================== */
function initScrollAndKeys() {
  window.addEventListener('scroll', () => {
    const docH = document.documentElement.scrollHeight - window.innerHeight;
    const pct = docH > 0 ? Math.min(100, Math.max(0, (window.scrollY / docH) * 100)) : 0;
    $('#readingProgress').style.width = `${pct}%`;
  }, { passive: true });

  window.addEventListener('keydown', (e) => {
    const tag = (document.activeElement?.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
    if (e.key === '/' || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k')) {
      if (state.view === 'daily') {
        e.preventDefault();
        $('#storySearch').focus();
      }
    }
  });
}

/* ==================== CHARTS (RESTRAINED SWISS PALETTE) ==================== */
function destroyCharts() {
  state.charts.forEach((c) => { try { c.destroy(); } catch {} });
  state.charts = [];
}

function buildChart(canvas, chartSpec) {
  if (!canvas || !chartSpec || typeof Chart === 'undefined') return null;
  const isDark = document.documentElement.getAttribute('data-theme') !== 'light';
  const ink = isDark ? '#A0A3AC' : '#4B4841';
  const grid = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(20,20,19,0.08)';
  const accent = isDark ? '#E06D43' : '#B83B1D';
  const muted = isDark ? '#3A404D' : '#BEB6A7';
  const secondary = isDark ? '#7EA6E0' : '#2F5AA8';

  const type = chartSpec.type === 'horizontalBar' ? 'bar' : (chartSpec.type || 'bar');
  const isHorizontal = chartSpec.type === 'horizontalBar';

  const datasets = (chartSpec.datasets || []).map((ds, idx) => {
    if (type === 'radar') {
      const col = idx === 0 ? accent : secondary;
      return {
        label: ds.label || '',
        data: ds.data || [],
        borderColor: col,
        backgroundColor: col + '26',
        pointBackgroundColor: col,
        borderWidth: 1.75,
      };
    }
    if (type === 'doughnut' || type === 'pie') {
      const cols = [accent, secondary, '#4BB58A', '#D6A654', muted, '#6B7280'];
      return {
        label: ds.label || '',
        data: ds.data || [],
        backgroundColor: (ds.data || []).map((_, i) => cols[i % cols.length]),
        borderColor: isDark ? '#0B0C0E' : '#F5F2EB',
        borderWidth: 2,
      };
    }
    return {
      label: ds.label || '',
      data: ds.data || [],
      backgroundColor: (ds.data || []).map((_, i) => (i === 0 ? accent : muted)),
      hoverBackgroundColor: accent,
      borderWidth: 0,
      borderRadius: 2,
      barThickness: isHorizontal ? 16 : 24,
    };
  });

  const scales =
    type === 'doughnut' || type === 'pie'
      ? {}
      : type === 'radar'
        ? {
            r: {
              grid: { color: grid },
              angleLines: { color: grid },
              pointLabels: { color: ink, font: { family: 'JetBrains Mono', size: 10 } },
              ticks: { display: false, beginAtZero: true },
            },
          }
        : {
            x: {
              beginAtZero: true,
              grid: { display: isHorizontal, color: grid },
              border: { display: false },
              ticks: { color: ink, font: { family: 'JetBrains Mono', size: 10 } },
            },
            y: {
              beginAtZero: true,
              grid: { display: !isHorizontal, color: grid },
              border: { display: false },
              ticks: { color: ink, font: { family: 'Inter', size: 11 } },
            },
          };

  const chart = new Chart(canvas, {
    type,
    data: { labels: chartSpec.labels || [], datasets },
    options: {
      indexAxis: isHorizontal ? 'y' : 'x',
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: datasets.length > 1 || type === 'doughnut' || type === 'pie',
          labels: { color: ink, font: { family: 'JetBrains Mono', size: 10 }, boxWidth: 10 },
        },
        tooltip: {
          backgroundColor: isDark ? '#161920' : '#141413',
          titleColor: '#F1EEE8',
          bodyColor: '#D1D5DB',
          borderColor: isDark ? '#363B47' : '#141413',
          borderWidth: 1,
          padding: 9,
          cornerRadius: 2,
          titleFont: { family: 'JetBrains Mono', size: 11 },
          bodyFont: { family: 'JetBrains Mono', size: 11 },
        },
      },
      scales,
    },
  });
  state.charts.push(chart);
  return chart;
}

/* ==================== DAILY BROADSHEET RENDER ==================== */
function renderDaily(data) {
  state.currentDaily = data;
  destroyCharts();

  $('#dailyEdition').textContent = data.edition ? `AUSGABE ${data.edition}` : 'DAILY EDITION';
  $('#dailyDateLabel').textContent = data.weekday_de ? `${data.weekday_de}, ${data.date}` : data.date;
  $('#dailyReadTime').textContent = `~${data.reading_time_min || 5} MIN. LESEZEIT`;
  $('#dailyMoodTag').textContent = data.mood_tag || '';

  // Telemetry strip
  $('#metricsStrip').innerHTML = (data.metrics_strip || [])
    .map(
      (m) => `
      <div class="telemetry-cell">
        <span class="telemetry-label">${esc(m.label)}</span>
        <div class="telemetry-val-row">
          <span class="telemetry-val ${esc(m.tone || '')}">${esc(m.value)}</span>
          <span class="telemetry-delta">${esc(m.delta || '')}</span>
        </div>
      </div>`
    )
    .join('');

  // Executive pulse with direct inline source link
  $('#executivePulseList').innerHTML = (data.executive_pulse || [])
    .map(
      (p, i) => `
      <li class="pulse-item">
        <span class="pulse-num">0${i + 1}</span>
        <div class="pulse-text">
          <span class="pulse-tag">${esc(p.tag || 'Signal')}</span>
          ${esc(p.text)}
          ${
            p.source_url
              ? `<a class="inline-source" href="${esc(p.source_url)}" target="_blank" rel="noopener noreferrer">${esc(p.source_name || 'Quelle')}${ICO.ext}</a>`
              : ''
          }
        </div>
      </li>`
    )
    .join('');

  // Chart
  if (data.chart) {
    $('#dailyChartTitle').textContent = data.chart.title || 'Signal-Daten';
    $('#dailyChartSubtitle').textContent = data.chart.subtitle || '';
    renderDailyChart(data.chart);
  }

  // Founder Lens Memo
  const fl = data.founder_lens || {};
  const cc = fl.cross_connection || {};
  const opp = fl.opportunity_radar || {};
  $('#founderLensBody').innerHTML = `
    <div class="memo-entry">
      <span class="memo-label">Querverbindung des Tages</span>
      <h3 class="memo-title">${esc(cc.title || '')}</h3>
      <p class="memo-body">${esc(cc.analysis || '')}</p>
    </div>
    <div class="memo-entry" style="padding-top:16px;border-top:1px solid var(--rule)">
      <span class="memo-label">Opportunity Radar</span>
      <h3 class="memo-title">${esc(opp.title || '')}</h3>
      <div class="memo-dl">
        ${opp.problem ? `<div class="memo-dl-row"><strong>Problem</strong>${esc(opp.problem)}</div>` : ''}
        ${opp.enabler ? `<div class="memo-dl-row"><strong>Tech-Enabler</strong>${esc(opp.enabler)}</div>` : ''}
        ${opp.hypothesis ? `<div class="memo-dl-row"><strong>Gründer-Hypothese</strong>${esc(opp.hypothesis)}</div>` : ''}
      </div>
    </div>
  `;

  renderCategoryFilters(data.stories || []);
  renderDispatches();
  renderQuickRadar(data.quick_radar || []);
  updateReadTracker();
}

function renderDailyChart(chartSpec) {
  destroyCharts();
  const canvas = $('#dailyChartCanvas');
  if (canvas && chartSpec) buildChart(canvas, chartSpec);
}

function renderCategoryFilters(stories) {
  const counts = { all: stories.length, us_tech: 0, munich_eu: 0, economy: 0, world: 0 };
  stories.forEach((s) => { if (counts[s.category] !== undefined) counts[s.category]++; });

  const defs = [
    { key: 'all', label: 'Alle' },
    { key: 'us_tech', label: CAT_META.us_tech.label },
    { key: 'munich_eu', label: CAT_META.munich_eu.label },
    { key: 'economy', label: CAT_META.economy.label },
    { key: 'world', label: CAT_META.world.label },
  ];

  $('#categoryFilters').innerHTML = defs
    .map(
      (d) => `
      <button class="cat-tab ${state.categoryFilter === d.key ? 'active' : ''}" data-cat="${d.key}">
        ${d.key !== 'all' ? `<span class="cat-dot dot-${d.key}"></span>` : ''}
        ${d.label} <span class="cnt">${counts[d.key] || 0}</span>
      </button>`
    )
    .join('');

  $$('#categoryFilters .cat-tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.categoryFilter = btn.dataset.cat;
      renderCategoryFilters(state.currentDaily?.stories || []);
      renderDispatches();
    });
  });
}

function renderSourcesHtml(story) {
  const list = getStorySources(story);
  if (!list.length) return '';
  return `
    <div class="sources-row">
      <span class="sources-label">Quellen:</span>
      ${list
        .map(
          (src) =>
            `<a class="source-link" href="${esc(src.url)}" target="_blank" rel="noopener noreferrer">${esc(src.name)}${ICO.ext}</a>`
        )
        .join('')}
    </div>`;
}

function renderStoryActionsHtml(story, uid, isRead, isSaved) {
  return `
    <div class="dispatch-actions">
      ${story.details ? `<button class="util-btn btn-expand" data-target="${esc(uid)}">${ICO.chevron}<span>Kontext</span></button>` : ''}
      <button class="util-btn btn-deepdive" data-id="${esc(story.id)}">${ICO.copy}<span>Deep-Dive Prompt</span></button>
      <button class="util-btn btn-bookmark ${isSaved ? 'active' : ''}" data-id="${esc(story.id)}">${ICO.bookmark}<span>${isSaved ? 'Gemerkt' : 'Merken'}</span></button>
      <button class="util-btn btn-read ${isRead ? 'done' : ''}" data-uid="${esc(uid)}">${ICO.check}<span>${isRead ? 'Gelesen' : 'Abhaken'}</span></button>
    </div>`;
}

function bindStoryInteractions(rootEl, allStories) {
  rootEl.querySelectorAll('.btn-expand').forEach((btn) => {
    btn.addEventListener('click', () => {
      const box = rootEl.querySelector(`[data-details="${CSS.escape(btn.dataset.target)}"]`);
      if (!box) return;
      const hidden = box.classList.toggle('hidden');
      const span = btn.querySelector('span');
      if (span) span.textContent = hidden ? 'Kontext' : 'Weniger';
    });
  });

  rootEl.querySelectorAll('.btn-deepdive').forEach((btn) => {
    btn.addEventListener('click', () => {
      const s = allStories.find((x) => x.id === btn.dataset.id);
      if (!s) return;
      const prompt =
        s.deep_dive_prompt ||
        `Analysiere "${s.headline}" (${s.source_url}): Tech-Architektur, Geschäftsmodell, Wettbewerb in Europa und mögliche Startup-Ideen.`;
      copyText(prompt, 'Deep-Dive-Prompt kopiert');
    });
  });

  rootEl.querySelectorAll('.btn-bookmark').forEach((btn) => {
    btn.addEventListener('click', () => {
      const s = allStories.find((x) => x.id === btn.dataset.id);
      if (!s) return;
      const uid = storyUid(s);
      const idx = state.bookmarks.findIndex((b) => b.uid === uid);
      if (idx >= 0) {
        state.bookmarks.splice(idx, 1);
        showToast('Aus Merkliste entfernt');
      } else {
        state.bookmarks.unshift({
          uid,
          date: state.currentDailyDate,
          headline: s.headline,
          why_it_matters: s.why_it_matters,
          category: s.category,
          source_url: s.source_url,
          sources: getStorySources(s),
          deep_dive_prompt: s.deep_dive_prompt,
        });
        showToast('In Merkliste gespeichert');
      }
      saveStore();
      renderDispatches();
    });
  });

  rootEl.querySelectorAll('.btn-read').forEach((btn) => {
    btn.addEventListener('click', () => {
      const uid = btn.dataset.uid;
      if (state.readIds.has(uid)) state.readIds.delete(uid);
      else state.readIds.add(uid);
      saveStore();
      renderDispatches();
      updateReadTracker();
    });
  });
}

function renderDispatches() {
  const leadMount = $('#leadStoryMount');
  const container = $('#storiesContainer');
  const empty = $('#storiesEmpty');
  const allStories = state.currentDaily?.stories || [];

  container.classList.toggle('wire-mode', state.density === 'wire');

  const q = state.searchQuery.trim().toLowerCase();
  const isUnfiltered = state.categoryFilter === 'all' && !state.highSignalOnly && !q;

  const filtered = allStories.filter((s) => {
    if (state.categoryFilter !== 'all' && s.category !== state.categoryFilter) return false;
    if (state.highSignalOnly && s.signal !== 'high') return false;
    if (q) {
      const hay = `${s.headline} ${s.tldr} ${s.why_it_matters} ${(s.tags || []).join(' ')} ${s.source_name}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  // Render Lead Story on top when unfiltered
  let listStories = filtered;
  if (isUnfiltered && filtered.length > 0) {
    const lead = filtered[0];
    listStories = filtered.slice(1);
    const uid = storyUid(lead);
    const isRead = state.readIds.has(uid);
    const isSaved = state.bookmarks.some((b) => b.uid === uid);
    const cat = CAT_META[lead.category] || { short: lead.category };
    const primaryUrl = getStorySources(lead)[0]?.url || lead.source_url;

    leadMount.classList.remove('hidden');
    leadMount.classList.toggle('is-read', isRead);
    leadMount.innerHTML = `
      <div class="dispatch-meta">
        <span class="dispatch-cat">
          <span class="cat-dot dot-${esc(lead.category)}"></span>
          <span class="signal-flag">LEAD STORY</span>
          <span class="sep">/</span>
          ${esc(cat.short)}
        </span>
        <span class="score-mono">IMPACT ${esc(lead.impact_score || 9)}/10</span>
      </div>

      ${
        state.currentDaily?.hero_image
          ? `<figure class="lead-figure">
              <img src="${esc(state.currentDaily.hero_image)}" alt="${esc(state.currentDaily.hero_caption || lead.headline)}" loading="eager" />
              <figcaption class="lead-figcaption">
                <span>${esc(state.currentDaily.hero_caption || 'Titelgrafik')}</span>
                <span>${esc(state.currentDaily.date)}</span>
              </figcaption>
            </figure>`
          : ''
      }

      <h1 class="lead-headline">
        ${
          primaryUrl
            ? `<a class="headline-link" href="${esc(primaryUrl)}" target="_blank" rel="noopener noreferrer">${esc(lead.headline)}${ICO.ext}</a>`
            : esc(lead.headline)
        }
      </h1>
      <p class="lead-deck">${esc(lead.tldr)}</p>
      ${lead.why_it_matters ? `<div class="why-note"><span>Einordnung</span>${esc(lead.why_it_matters)}</div>` : ''}
      ${lead.details ? `<div class="dispatch-details hidden" data-details="${esc(uid)}" style="margin-top:12px">${esc(lead.details)}</div>` : ''}
      <div style="margin-top:14px">${renderSourcesHtml(lead)}</div>
      <div style="margin-top:10px">${renderStoryActionsHtml(lead, uid, isRead, isSaved)}</div>
    `;
    bindStoryInteractions(leadMount, allStories);
  } else {
    leadMount.classList.add('hidden');
    leadMount.innerHTML = '';
  }

  if (!listStories.length && !isUnfiltered) {
    container.innerHTML = '';
    empty.classList.remove('hidden');
    return;
  }
  empty.classList.add('hidden');

  container.innerHTML = listStories
    .map((s) => {
      const uid = storyUid(s);
      const isRead = state.readIds.has(uid);
      const isSaved = state.bookmarks.some((b) => b.uid === uid);
      const cat = CAT_META[s.category] || { short: s.category };
      const primaryUrl = getStorySources(s)[0]?.url || s.source_url;

      return `
      <article class="dispatch ${isRead ? 'is-read' : ''}" data-uid="${esc(uid)}">
        <div class="dispatch-meta">
          <span class="dispatch-cat">
            <span class="cat-dot dot-${esc(s.category)}"></span>
            ${esc(cat.short)}
            ${s.signal === 'high' ? `<span class="sep">·</span><span class="signal-flag">HIGH SIGNAL</span>` : ''}
          </span>
          <span class="score-mono">${esc(s.impact_score || 8)}/10</span>
        </div>

        <h3 class="dispatch-headline">
          ${
            primaryUrl
              ? `<a class="headline-link" href="${esc(primaryUrl)}" target="_blank" rel="noopener noreferrer">${esc(s.headline)}${ICO.ext}</a>`
              : esc(s.headline)
          }
        </h3>

        <p class="dispatch-tldr">${esc(s.tldr)}</p>
        ${s.why_it_matters ? `<div class="why-note"><span>Warum wichtig</span>${esc(s.why_it_matters)}</div>` : ''}
        ${s.details ? `<div class="dispatch-details hidden" data-details="${esc(uid)}">${esc(s.details)}</div>` : ''}
        ${renderSourcesHtml(s)}
        ${renderStoryActionsHtml(s, uid, isRead, isSaved)}
      </article>`;
    })
    .join('');

  bindStoryInteractions(container, allStories);
}

function updateReadTracker() {
  const stories = state.currentDaily?.stories || [];
  const total = stories.length;
  const done = stories.filter((s) => state.readIds.has(storyUid(s))).length;
  $('#readProgressText').textContent = `${done} / ${total} gelesen`;
  $('#readProgressFill').style.width = total ? `${Math.round((done / total) * 100)}%` : '0%';
}

function renderQuickRadar(items) {
  const sec = $('#quickRadarSection');
  if (!items.length) {
    sec.classList.add('hidden');
    return;
  }
  sec.classList.remove('hidden');
  $('#quickRadarList').innerHTML = items
    .map(
      (r) => `
      <a class="radar-row" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">
        <div>
          <div class="radar-title">${esc(r.title)}${ICO.ext}</div>
          <div class="radar-desc">${esc(r.one_liner)}</div>
        </div>
        <span class="radar-tag">${esc(r.tag || 'Link')}</span>
      </a>`
    )
    .join('');
}

/* ==================== WEEKLY MAGAZINE RENDER ==================== */
function renderWeekly(w) {
  state.currentWeekly = w;
  destroyCharts();

  if (!w) {
    $('#weeklyEmptyState').classList.remove('hidden');
    $('#weeklyContentWrap').classList.add('hidden');
    return;
  }

  $('#weeklyEmptyState').classList.add('hidden');
  $('#weeklyContentWrap').classList.remove('hidden');

  const sections = [
    { id: 'sec-synth', label: '01 · Executive Synthese' },
    { id: 'sec-charts', label: '02 · Daten & Charts' },
    { id: 'sec-shifts', label: '03 · Makro- & Tech-Shifts' },
    { id: 'sec-teardowns', label: '04 · Startup-Teardowns' },
    { id: 'sec-gaps', label: '05 · US vs. München/EU' },
    { id: 'sec-ideas', label: '06 · Startup-Ideen & MVPs' },
    { id: 'sec-reads', label: '07 · Deep-Reads' },
  ];

  $('#weeklyTocLinks').innerHTML = sections
    .map((s) => `<a class="toc-link" href="#${s.id}">${s.label}</a>`)
    .join('');

  $('#weeklyTocMeta').innerHTML = `
    <span>AUSGABE · ${esc(w.week_id)}</span>
    <span>LESEZEIT · ~${esc(w.reading_time_min || 50)} MIN.</span>
    <span>ROHDATEN · ${esc(w.raw_items_analyzed || '—')} ITEMS</span>
  `;

  $('#weeklyArticle').innerHTML = `
    <header class="weekly-section">
      <div class="mono-kicker accent">WEEKLY DEEP DIVE · ${esc(w.week_id)} · ${esc(w.date_range || '')}</div>
      <h1 class="display-title">${esc(w.title)}</h1>
      <p class="lead-copy" style="margin-bottom:0">${esc(w.subtitle || '')}</p>
    </header>

    <section id="sec-synth" class="weekly-section weekly-prose">
      <h2>01 · Executive Synthese der Woche</h2>
      ${(w.executive_synthesis || []).map((p) => `<p>${esc(p)}</p>`).join('')}
    </section>

    <section id="sec-charts" class="weekly-section">
      <h2>02 · Daten &amp; Signal-Visualisierung</h2>
      <div class="weekly-charts-grid">
        ${(w.charts || [])
          .map(
            (c, i) => `
            <div>
              <h3 class="rail-heading">${esc(c.title)}</h3>
              <p class="rail-sub">${esc(c.subtitle || '')}</p>
              <div class="chart-wrap"><canvas id="weeklyChart_${i}"></canvas></div>
            </div>`
          )
          .join('')}
      </div>
    </section>

    <section id="sec-shifts" class="weekly-section">
      <h2>03 · Tektonische Makro- &amp; Tech-Shifts</h2>
      ${(w.macro_shifts || [])
        .map(
          (m) => `
          <div class="dossier-card">
            <span class="mono-kicker accent">${esc(m.category || 'Shift')}</span>
            <h3>${esc(m.title)}</h3>
            <p><strong>These:</strong> ${esc(m.thesis)}</p>
            ${m.deep_analysis ? `<p style="color:var(--ink-2);line-height:1.7">${esc(m.deep_analysis)}</p>` : ''}
            ${(m.evidence || []).length ? `<ul class="memo-dl" style="padding-left:16px">${m.evidence.map((e) => `<li class="memo-dl-row">${esc(e)}</li>`).join('')}</ul>` : ''}
            ${m.implication ? `<div class="why-note" style="margin-top:12px"><span>12–24 Monate</span>${esc(m.implication)}</div>` : ''}
          </div>`
        )
        .join('')}
    </section>

    <section id="sec-teardowns" class="weekly-section">
      <h2>04 · Breakthrough- &amp; Startup-Teardowns</h2>
      ${(w.teardowns || [])
        .map(
          (t) => `
          <div class="dossier-card">
            <div class="dispatch-meta">
              <span class="mono-kicker accent">${esc(t.category || 'Teardown')}</span>
              ${t.url ? `<a class="source-link" href="${esc(t.url)}" target="_blank" rel="noopener noreferrer">Originalquelle${ICO.ext}</a>` : ''}
            </div>
            <h3>${esc(t.name)}</h3>
            <p style="color:var(--ink-2)">${esc(t.tagline || '')}</p>
            <div class="kv-grid">
              <div class="kv-cell"><strong>Problem</strong>${esc(t.problem)}</div>
              <div class="kv-cell"><strong>Mechanik / Tech</strong>${esc(t.how_it_works)}</div>
              <div class="kv-cell"><strong>Business Model &amp; Moat</strong>${esc(t.business_model_and_moat)}</div>
              <div class="kv-cell"><strong>Risiken &amp; Kritik</strong>${esc(t.risks_and_critique || '—')}</div>
            </div>
            ${t.founder_lesson ? `<div class="why-note" style="margin-top:12px"><span>Gründer-Lektion</span>${esc(t.founder_lesson)}</div>` : ''}
          </div>`
        )
        .join('')}
    </section>

    <section id="sec-gaps" class="weekly-section">
      <h2>05 · US vs. München &amp; EU Gap Analysis</h2>
      ${(w.us_vs_eu_gaps || [])
        .map(
          (g) => `
          <div class="dossier-card">
            <span class="mono-kicker accent">OPPORTUNITY SCORE · ${esc(g.opportunity_score || 8)}/10</span>
            <div class="kv-grid">
              <div class="kv-cell"><strong>US-Trend</strong>${esc(g.trend_us)}</div>
              <div class="kv-cell"><strong>DACH / EU Realität</strong>${esc(g.eu_dach_reality)}</div>
            </div>
            <div class="why-note" style="margin-top:12px"><span>München / TUM-Winkel</span>${esc(g.munich_angle)}</div>
          </div>`
        )
        .join('')}
    </section>

    <section id="sec-ideas" class="weekly-section">
      <h2>06 · Konkrete Startup-Ideen &amp; 48h-MVPs</h2>
      ${(w.startup_ideas || [])
        .map(
          (idea, idx) => `
          <div class="dossier-card">
            <div class="dispatch-meta">
              <span class="mono-kicker accent">${esc(idea.sector || 'Startup-Idee')}</span>
              <button class="util-btn btn-weekly-idea" data-idx="${idx}">${ICO.copy}<span>Deep-Dive Prompt</span></button>
            </div>
            <h3>${esc(idea.title)}</h3>
            <div class="kv-grid">
              <div class="kv-cell"><strong>Zielkunde</strong>${esc(idea.target_customer)}</div>
              <div class="kv-cell"><strong>Schmerzpunkt</strong>${esc(idea.pain_point)}</div>
              <div class="kv-cell"><strong>Why Now?</strong>${esc(idea.why_now)}</div>
              <div class="kv-cell"><strong>48h-MVP Test</strong>${esc(idea.mvp_48h)}</div>
            </div>
            ${idea.moat_potential ? `<div class="why-note" style="margin-top:12px"><span>Moat-Potenzial</span>${esc(idea.moat_potential)}</div>` : ''}
          </div>`
        )
        .join('')}
    </section>

    <section id="sec-reads" class="weekly-section">
      <h2>07 · Kuratierte Deep-Reads</h2>
      <div class="radar-wire">
        ${(w.deep_reads || [])
          .map(
            (r) => `
            <a class="radar-row" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">
              <div>
                <div class="radar-title">${esc(r.title)}${ICO.ext}</div>
                <div class="radar-desc">${esc(r.why_read)}</div>
              </div>
              <span class="radar-tag">${esc(r.source)} · ${esc(r.est_min || 10)}m</span>
            </a>`
          )
          .join('')}
      </div>
    </section>
  `;

  renderWeeklyCharts(w.charts || []);

  $$('.btn-weekly-idea').forEach((btn) => {
    btn.addEventListener('click', () => {
      const idea = (w.startup_ideas || [])[Number(btn.dataset.idx)];
      if (!idea) return;
      copyText(
        idea.deep_dive_prompt || `Validiere und entwirf einen konkreten Prototyp & Go-To-Market-Plan in München/DACH für: "${idea.title}" (${idea.pain_point}).`,
        'Startup-Ideen-Prompt kopiert'
      );
    });
  });
}

function renderWeeklyCharts(charts) {
  destroyCharts();
  (charts || []).forEach((c, i) => {
    const canvas = $(`#weeklyChart_${i}`);
    if (canvas) buildChart(canvas, c);
  });
}

/* ==================== VAULT RENDER ==================== */
function renderVault() {
  const ideasEl = $('#ideasList');
  if (!state.ideas.length) {
    ideasEl.innerHTML = '<p style="color:var(--ink-3);font-size:0.86rem">Noch keine Ideen notiert.</p>';
  } else {
    ideasEl.innerHTML = state.ideas
      .map(
        (idea, idx) => `
        <div class="vault-item">
          <div class="vault-item-head">
            <div>
              <strong>${esc(idea.title)}</strong>
              ${idea.tag ? `<span class="mono-kicker" style="margin-left:8px">${esc(idea.tag)}</span>` : ''}
            </div>
            <button class="util-btn btn-del-idea" data-idx="${idx}">Entfernen</button>
          </div>
          ${idea.notes ? `<p style="margin:0;font-size:0.84rem;color:var(--ink-2)">${esc(idea.notes)}</p>` : ''}
          <span class="mono-kicker">${esc(idea.created)}</span>
        </div>`
      )
      .join('');
    ideasEl.querySelectorAll('.btn-del-idea').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.ideas.splice(Number(btn.dataset.idx), 1);
        saveStore();
        renderVault();
      });
    });
  }

  const savedEl = $('#savedStoriesList');
  if (!state.bookmarks.length) {
    savedEl.innerHTML = '<p style="color:var(--ink-3);font-size:0.86rem">Noch keine Meldungen gemerkt.</p>';
  } else {
    savedEl.innerHTML = state.bookmarks
      .map(
        (b, idx) => `
        <div class="vault-item">
          <div class="vault-item-head">
            <span class="mono-kicker">${esc(b.date || '')}</span>
            <button class="util-btn btn-del-bm" data-idx="${idx}">Entfernen</button>
          </div>
          <a class="headline-link" style="font-family:var(--font-serif);font-size:1.05rem;font-weight:600" href="${esc(b.source_url || '#')}" target="_blank" rel="noopener noreferrer">
            ${esc(b.headline)}${ICO.ext}
          </a>
          ${b.why_it_matters ? `<p style="margin:0;font-size:0.83rem;color:var(--ink-2)">${esc(b.why_it_matters)}</p>` : ''}
          <div class="dispatch-actions" style="padding-top:4px">
            <button class="util-btn btn-bm-prompt" data-idx="${idx}">${ICO.copy}<span>Deep-Dive Prompt</span></button>
          </div>
        </div>`
      )
      .join('');
    savedEl.querySelectorAll('.btn-del-bm').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.bookmarks.splice(Number(btn.dataset.idx), 1);
        saveStore();
        renderVault();
      });
    });
    savedEl.querySelectorAll('.btn-bm-prompt').forEach((btn) => {
      btn.addEventListener('click', () => {
        const b = state.bookmarks[Number(btn.dataset.idx)];
        copyText(b.deep_dive_prompt || `Analysiere "${b.headline}" (${b.source_url}) aus Gründer-Perspektive.`, 'Prompt kopiert');
      });
    });
  }
}

/* ==================== NAVIGATION & LOADING ==================== */
function populateArchivePicker() {
  const sel = $('#archiveSelect');
  const wrap = $('#archivePickerWrap');

  if (state.view === 'daily') {
    wrap.classList.remove('hidden');
    const items = state.manifest?.daily || [];
    sel.innerHTML = items
      .map((d) => `<option value="${esc(d.date)}" ${d.date === state.currentDailyDate ? 'selected' : ''}>${esc(d.date)} · ${esc(d.weekday_de || '')}</option>`)
      .join('');
  } else if (state.view === 'weekly') {
    const items = state.manifest?.weekly || [];
    if (!items.length) {
      wrap.classList.add('hidden');
      return;
    }
    wrap.classList.remove('hidden');
    sel.innerHTML = items
      .map((w) => `<option value="${esc(w.week_id)}" ${w.week_id === state.currentWeeklyId ? 'selected' : ''}>${esc(w.week_id)} · ${esc(w.date_range || '')}</option>`)
      .join('');
  } else {
    wrap.classList.add('hidden');
  }
}

async function loadDaily(dateStr) {
  const entry = (state.manifest?.daily || []).find((d) => d.date === dateStr) || state.manifest?.daily?.[0];
  if (!entry) return;
  state.currentDailyDate = entry.date;
  const res = await fetch(`${entry.path}?t=${Date.now()}`);
  const data = await res.json();
  renderDaily(data);
  populateArchivePicker();
}

async function loadWeekly(weekId) {
  const entry = (state.manifest?.weekly || []).find((w) => w.week_id === weekId) || state.manifest?.weekly?.[0];
  if (!entry) {
    renderWeekly(null);
    populateArchivePicker();
    return;
  }
  state.currentWeeklyId = entry.week_id;
  const res = await fetch(`${entry.path}?t=${Date.now()}`);
  const data = await res.json();
  renderWeekly(data);
  populateArchivePicker();
}

async function switchView(view) {
  state.view = view;
  $$('.nav-tab').forEach((b) => {
    const active = b.dataset.view === view;
    b.classList.toggle('active', active);
    b.setAttribute('aria-selected', String(active));
  });

  $('#dailyView').classList.toggle('hidden', view !== 'daily');
  $('#weeklyView').classList.toggle('hidden', view !== 'weekly');
  $('#vaultView').classList.toggle('hidden', view !== 'vault');

  populateArchivePicker();
  window.scrollTo({ top: 0, behavior: 'instant' });

  if (view === 'daily') {
    if (!state.currentDaily) await loadDaily(state.manifest?.latest_daily);
    else renderDailyChart(state.currentDaily.chart);
  } else if (view === 'weekly') {
    await loadWeekly(state.currentWeeklyId || state.manifest?.latest_weekly);
  } else if (view === 'vault') {
    renderVault();
  }
}

/* ==================== INIT ==================== */
async function init() {
  initTheme();
  initScrollAndKeys();
  updateVaultBadge();

  $$('.density-btn').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.density === state.density);
    btn.addEventListener('click', () => {
      state.density = btn.dataset.density;
      $$('.density-btn').forEach((b) => b.classList.toggle('active', b === btn));
      saveStore();
      renderDispatches();
    });
  });

  $$('.nav-tab').forEach((btn) => btn.addEventListener('click', () => switchView(btn.dataset.view)));
  $('#brandHome').addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));

  $('#archiveSelect').addEventListener('change', (e) => {
    if (state.view === 'daily') loadDaily(e.target.value);
    else if (state.view === 'weekly') loadWeekly(e.target.value);
  });

  $('#storySearch').addEventListener('input', (e) => {
    state.searchQuery = e.target.value;
    renderDispatches();
  });

  $('#highSignalToggle').addEventListener('click', (e) => {
    state.highSignalOnly = !state.highSignalOnly;
    e.currentTarget.classList.toggle('active', state.highSignalOnly);
    e.currentTarget.setAttribute('aria-pressed', String(state.highSignalOnly));
    renderDispatches();
  });

  $('#resetFiltersBtn').addEventListener('click', () => {
    state.categoryFilter = 'all';
    state.highSignalOnly = false;
    state.searchQuery = '';
    $('#storySearch').value = '';
    $('#highSignalToggle').classList.remove('active');
    renderCategoryFilters(state.currentDaily?.stories || []);
    renderDispatches();
  });

  $('#copyWeeklyPromptBtn').addEventListener('click', () => {
    copyText(
      'Erstelle bitte jetzt den Founder Pulse Weekly Deep Dive gemäß prompts/weekly_deep_dive.md im Ordner c:\\Users\\elena\\Antigravity\\founder-pulse.',
      'Weekly Deep-Dive Befehl kopiert'
    );
  });

  $('#ideaForm').addEventListener('submit', (e) => {
    e.preventDefault();
    const title = $('#ideaTitle').value.trim();
    if (!title) return;
    state.ideas.unshift({
      title,
      notes: $('#ideaNotes').value.trim(),
      tag: $('#ideaTag').value.trim(),
      created: new Date().toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }),
    });
    $('#ideaTitle').value = '';
    $('#ideaNotes').value = '';
    $('#ideaTag').value = '';
    saveStore();
    renderVault();
    showToast('Idee gespeichert');
  });

  $('#exportVaultBtn').addEventListener('click', () => {
    const lines = ['# Founder Pulse — Ideen & Merkliste\n'];
    if (state.ideas.length) {
      lines.push('## Eigene Startup-Ideen');
      state.ideas.forEach((i) => lines.push(`- **${i.title}** ${i.tag ? `(${i.tag})` : ''}: ${i.notes || '—'}`));
      lines.push('');
    }
    if (state.bookmarks.length) {
      lines.push('## Gemerkte Meldungen');
      state.bookmarks.forEach((b) => lines.push(`- [${b.date}] **${b.headline}** — ${b.why_it_matters || ''} (${b.source_url || ''})`));
    }
    copyText(lines.join('\n'), 'Merkliste als Markdown kopiert');
  });

  try {
    const res = await fetch(`data/index.json?t=${Date.now()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.manifest = await res.json();
    $('#loadingState').classList.add('hidden');
    if (state.manifest.updated_at) {
      const dt = new Date(state.manifest.updated_at);
      $('#footerUpdated').textContent = `STAND ${dt.toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' }).toUpperCase()}`;
    }
    await switchView('daily');
  } catch (err) {
    $('#loadingState').classList.add('hidden');
    $('#errorState').classList.remove('hidden');
    $('#errorMsg').textContent = `Manifest data/index.json konnte nicht geladen werden (${err.message}).`;
  }
}

document.addEventListener('DOMContentLoaded', init);
