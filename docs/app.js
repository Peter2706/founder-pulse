/* Founder Pulse — Interactive Frontend Controller */

const CAT_META = {
  us_tech: { label: '⚡ US Tech & AI', short: 'US Tech', color: '#818cf8' },
  munich_eu: { label: '🏔️ München & EU', short: 'MUC / EU', color: '#34d399' },
  economy: { label: '📈 Wirtschaft', short: 'Wirtschaft', color: '#fbbf24' },
  world: { label: '🌍 Welt & Politik', short: 'Welt', color: '#38bdf8' },
};

const STORE_KEYS = {
  theme: 'fp_theme',
  read: 'fp_read_ids',
  bookmarks: 'fp_bookmarks',
  ideas: 'fp_ideas',
  density: 'fp_density',
};

const state = {
  manifest: null,
  view: 'daily', // daily | weekly | vault
  currentDailyDate: null,
  currentDaily: null,
  currentWeeklyId: null,
  currentWeekly: null,
  categoryFilter: 'all',
  highSignalOnly: false,
  searchQuery: '',
  density: localStorage.getItem(STORE_KEYS.density) || 'cards',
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
  showToast._t = setTimeout(() => el.classList.add('hidden'), 2600);
}

async function copyText(text, toastMsg = 'In Zwischenablage kopiert!') {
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
  $('#themeIcon').textContent = theme === 'dark' ? '☀' : '☾';
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', theme === 'dark' ? '#090b10' : '#f6f8fb');
}

/* ==================== SCROLL PROGRESS ==================== */
function initScrollProgress() {
  window.addEventListener('scroll', () => {
    const docH = document.documentElement.scrollHeight - window.innerHeight;
    const pct = docH > 0 ? Math.min(100, Math.max(0, (window.scrollY / docH) * 100)) : 0;
    $('#readingProgress').style.width = `${pct}%`;
  }, { passive: true });
}

/* ==================== CHARTS ==================== */
function destroyCharts() {
  state.charts.forEach((c) => { try { c.destroy(); } catch {} });
  state.charts = [];
}

function buildChart(canvas, chartSpec) {
  if (!canvas || !chartSpec || typeof Chart === 'undefined') return null;
  const isDark = document.documentElement.getAttribute('data-theme') !== 'light';
  const textColor = isDark ? '#94a3b8' : '#475569';
  const gridColor = isDark ? 'rgba(255,255,255,0.07)' : 'rgba(15,23,42,0.08)';
  const palette = ['#818cf8', '#34d399', '#fbbf24', '#38bdf8', '#fb7185', '#c084fc'];

  const type = chartSpec.type === 'horizontalBar' ? 'bar' : (chartSpec.type || 'bar');
  const isHorizontal = chartSpec.type === 'horizontalBar';

  const datasets = (chartSpec.datasets || []).map((ds, idx) => {
    const baseColor = palette[idx % palette.length];
    if (type === 'doughnut' || type === 'pie') {
      return {
        label: ds.label || '',
        data: ds.data || [],
        backgroundColor: (ds.data || []).map((_, i) => palette[i % palette.length] + 'cc'),
        borderColor: isDark ? '#131826' : '#ffffff',
        borderWidth: 2,
      };
    }
    if (type === 'radar') {
      return {
        label: ds.label || '',
        data: ds.data || [],
        borderColor: baseColor,
        backgroundColor: baseColor + '33',
        pointBackgroundColor: baseColor,
        borderWidth: 2,
      };
    }
    return {
      label: ds.label || '',
      data: ds.data || [],
      backgroundColor: (ds.data || []).map((_, i) =>
        (chartSpec.datasets.length === 1 ? palette[i % palette.length] : baseColor) + 'cc'
      ),
      borderColor: (ds.data || []).map((_, i) =>
        chartSpec.datasets.length === 1 ? palette[i % palette.length] : baseColor
      ),
      borderWidth: 1.5,
      borderRadius: 6,
      maxBarThickness: 38,
    };
  });

  const scales =
    type === 'doughnut' || type === 'pie'
      ? {}
      : type === 'radar'
        ? {
            r: {
              grid: { color: gridColor },
              angleLines: { color: gridColor },
              pointLabels: { color: textColor, font: { family: 'JetBrains Mono', size: 11 } },
              ticks: { display: false, beginAtZero: true },
            },
          }
        : {
            x: {
              grid: { display: isHorizontal, color: gridColor },
              ticks: { color: textColor, font: { family: 'JetBrains Mono', size: 11 } },
            },
            y: {
              beginAtZero: true,
              grid: { display: !isHorizontal, color: gridColor },
              ticks: { color: textColor, font: { family: 'JetBrains Mono', size: 11 } },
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
          labels: { color: textColor, font: { family: 'Inter', size: 11 }, boxWidth: 12 },
        },
        tooltip: {
          backgroundColor: isDark ? '#0f172a' : '#1e293b',
          titleColor: '#f8fafc',
          bodyColor: '#cbd5e1',
          borderColor: 'rgba(129,140,248,0.35)',
          borderWidth: 1,
          padding: 10,
          cornerRadius: 8,
        },
      },
      scales,
    },
  });
  state.charts.push(chart);
  return chart;
}

/* ==================== DAILY RENDER ==================== */
function renderDaily(data) {
  state.currentDaily = data;
  destroyCharts();

  const dateLabel = data.weekday_de ? `${data.weekday_de}, ${data.date}` : data.date;
  $('#dailyDateBadge').textContent = dateLabel;
  $('#dailyMoodBadge').textContent = data.mood_tag || 'Daily Signal';
  $('#dailyReadTime').textContent = `⏱ ~${data.reading_time_min || 5} Min. Lesezeit`;

  // Metrics strip
  $('#metricsStrip').innerHTML = (data.metrics_strip || [])
    .map(
      (m) => `
      <div class="metric-card">
        <span class="metric-label">${esc(m.label)}</span>
        <div class="metric-row">
          <span class="metric-value">${esc(m.value)}</span>
          <span class="metric-delta">${esc(m.delta || '')}</span>
        </div>
      </div>`
    )
    .join('');

  // Executive pulse
  $('#executivePulseList').innerHTML = (data.executive_pulse || [])
    .map(
      (p) => `
      <li class="pulse-item">
        <span class="cat-chip cat-${esc(p.category || 'us_tech')}">${esc(p.tag || 'Signal')}</span>
        <span>${esc(p.text)}</span>
      </li>`
    )
    .join('');

  // Chart
  if (data.chart) {
    $('#dailyChartTitle').textContent = data.chart.title || 'Signal-Visualisierung';
    $('#dailyChartSubtitle').textContent = data.chart.subtitle || '';
    renderDailyChart(data.chart);
  }

  // Founder Lens
  const fl = data.founder_lens || {};
  const cc = fl.cross_connection || {};
  const opp = fl.opportunity_radar || {};
  $('#founderLensBody').innerHTML = `
    <div class="lens-block">
      <div class="lens-kicker">🔗 Querverbindung des Tages</div>
      <h3>${esc(cc.title || 'Trend-Muster')}</h3>
      <p>${esc(cc.analysis || '')}</p>
    </div>
    <div class="lens-block">
      <div class="lens-kicker">🎯 Opportunity &amp; Startup Radar</div>
      <h3>${esc(opp.title || 'Chancen-Hypothese')}</h3>
      <ul class="lens-meta-list">
        ${opp.problem ? `<li><strong>Problem:</strong> ${esc(opp.problem)}</li>` : ''}
        ${opp.enabler ? `<li><strong>Enabler:</strong> ${esc(opp.enabler)}</li>` : ''}
        ${opp.hypothesis ? `<li><strong>Idee:</strong> ${esc(opp.hypothesis)}</li>` : ''}
      </ul>
    </div>
  `;

  renderCategoryFilters(data.stories || []);
  renderStories();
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
  stories.forEach((s) => {
    if (counts[s.category] !== undefined) counts[s.category]++;
  });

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
      <button class="filter-pill ${state.categoryFilter === d.key ? 'active' : ''}" data-cat="${d.key}">
        ${d.label} <span class="cnt">${counts[d.key] || 0}</span>
      </button>`
    )
    .join('');

  $$('#categoryFilters .filter-pill').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.categoryFilter = btn.dataset.cat;
      renderCategoryFilters(state.currentDaily?.stories || []);
      renderStories();
    });
  });
}

function renderImpactDots(score) {
  const s = Math.max(1, Math.min(10, Number(score) || 7));
  const bars = Math.round(s / 2);
  let html = '<span class="impact-dots" aria-hidden="true">';
  for (let i = 1; i <= 5; i++) {
    html += `<span class="impact-dot ${i <= bars ? 'filled' : ''}"></span>`;
  }
  html += `</span><span>${s}/10</span>`;
  return html;
}

function storyUid(story) {
  return `${state.currentDailyDate || 'd'}_${story.id}`;
}

function renderStories() {
  const container = $('#storiesContainer');
  const empty = $('#storiesEmpty');
  const stories = state.currentDaily?.stories || [];

  container.classList.toggle('compact-mode', state.density === 'compact');

  const q = state.searchQuery.trim().toLowerCase();
  const filtered = stories.filter((s) => {
    if (state.categoryFilter !== 'all' && s.category !== state.categoryFilter) return false;
    if (state.highSignalOnly && s.signal !== 'high') return false;
    if (q) {
      const hay = `${s.headline} ${s.tldr} ${s.why_it_matters} ${(s.tags || []).join(' ')} ${s.source_name}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  if (!filtered.length) {
    container.innerHTML = '';
    empty.classList.remove('hidden');
    return;
  }
  empty.classList.add('hidden');

  container.innerHTML = filtered
    .map((s) => {
      const uid = storyUid(s);
      const isRead = state.readIds.has(uid);
      const isSaved = state.bookmarks.some((b) => b.uid === uid);
      const cat = CAT_META[s.category] || { short: s.category };
      const signalLabel = s.signal === 'high' ? '🔥 High Signal' : s.signal === 'watch' ? '👀 Watch' : 'Signal';

      return `
      <article class="story-card ${isRead ? 'is-read' : ''}" data-uid="${esc(uid)}">
        <div class="story-top">
          <div class="story-badges">
            <span class="cat-chip cat-${esc(s.category)}">${esc(cat.short)}</span>
            <span class="signal-badge signal-${esc(s.signal || 'medium')}">${signalLabel}</span>
          </div>
          <div class="impact-meter" title="Impact-Score">${renderImpactDots(s.impact_score)}</div>
        </div>

        <h3 class="story-headline">${esc(s.headline)}</h3>
        <p class="story-tldr">${esc(s.tldr)}</p>

        ${s.why_it_matters ? `<div class="story-why"><strong>Warum wichtig:</strong> ${esc(s.why_it_matters)}</div>` : ''}

        ${s.details ? `<div class="story-details hidden" data-details="${esc(uid)}">${esc(s.details)}</div>` : ''}

        ${(s.tags || []).length ? `<div class="story-tags">${s.tags.map((t) => `<span class="mini-tag">#${esc(t)}</span>`).join('')}</div>` : ''}

        <div class="story-footer">
          <span class="story-source">${esc(s.source_name || '')}</span>
          <div class="story-actions">
            ${s.details ? `<button class="action-btn btn-expand" data-target="${esc(uid)}">Details ▾</button>` : ''}
            <button class="action-btn btn-deepdive" data-id="${esc(s.id)}" title="Prompt für Antigravity kopieren">Deep Dive 📋</button>
            <button class="action-btn btn-bookmark ${isSaved ? 'saved' : ''}" data-id="${esc(s.id)}">${isSaved ? '★ Gemerkt' : '☆ Merken'}</button>
            <button class="action-btn btn-read ${isRead ? 'done' : ''}" data-uid="${esc(uid)}">${isRead ? '✓ Gelesen' : '✓'}</button>
            ${s.source_url ? `<a class="action-btn" href="${esc(s.source_url)}" target="_blank" rel="noopener noreferrer">Quelle ↗</a>` : ''}
          </div>
        </div>
      </article>`;
    })
    .join('');

  // Bind card buttons
  container.querySelectorAll('.btn-expand').forEach((btn) => {
    btn.addEventListener('click', () => {
      const box = container.querySelector(`[data-details="${CSS.escape(btn.dataset.target)}"]`);
      if (!box) return;
      const open = box.classList.toggle('hidden');
      btn.textContent = open ? 'Details ▾' : 'Weniger ▴';
    });
  });

  container.querySelectorAll('.btn-deepdive').forEach((btn) => {
    btn.addEventListener('click', () => {
      const story = stories.find((x) => x.id === btn.dataset.id);
      if (!story) return;
      const prompt =
        story.deep_dive_prompt ||
        `Mach einen Deep Dive zu "${story.headline}" (${story.source_url}): Tech-Architektur, Geschäftsmodell, Wettbewerb in Europa/Deutschland und mögliche Startup-Ideen daraus.`;
      copyText(prompt, 'Deep-Dive-Prompt für Antigravity kopiert 📋');
    });
  });

  container.querySelectorAll('.btn-bookmark').forEach((btn) => {
    btn.addEventListener('click', () => {
      const story = stories.find((x) => x.id === btn.dataset.id);
      if (!story) return;
      const uid = storyUid(story);
      const idx = state.bookmarks.findIndex((b) => b.uid === uid);
      if (idx >= 0) {
        state.bookmarks.splice(idx, 1);
        showToast('Aus Merkliste entfernt');
      } else {
        state.bookmarks.unshift({
          uid,
          date: state.currentDailyDate,
          headline: story.headline,
          why_it_matters: story.why_it_matters,
          category: story.category,
          source_url: story.source_url,
          deep_dive_prompt: story.deep_dive_prompt,
        });
        showToast('In Merkliste gespeichert ★');
      }
      saveStore();
      renderStories();
    });
  });

  container.querySelectorAll('.btn-read').forEach((btn) => {
    btn.addEventListener('click', () => {
      const uid = btn.dataset.uid;
      if (state.readIds.has(uid)) state.readIds.delete(uid);
      else state.readIds.add(uid);
      saveStore();
      renderStories();
      updateReadTracker();
    });
  });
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
  $('#quickRadarGrid').innerHTML = items
    .map(
      (r) => `
      <a class="radar-item" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">
        <div>
          <div class="radar-title">${esc(r.title)}</div>
          <div class="radar-desc">${esc(r.one_liner)}</div>
        </div>
        <span class="mini-tag">${esc(r.tag || 'Radar')}</span>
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
    { id: 'sec-synth', label: '1. Executive Synthese' },
    { id: 'sec-charts', label: '2. Daten & Wochen-Charts' },
    { id: 'sec-shifts', label: '3. Makro- & Tech-Shifts' },
    { id: 'sec-teardowns', label: '4. Startup-Teardowns' },
    { id: 'sec-gaps', label: '5. US vs. München/EU Gaps' },
    { id: 'sec-ideas', label: '6. Startup-Ideen & MVPs' },
    { id: 'sec-reads', label: '7. Kuratierte Deep-Reads' },
  ];

  $('#weeklyTocLinks').innerHTML = sections
    .map((s) => `<a class="toc-link" href="#${s.id}">${s.label}</a>`)
    .join('');

  $('#weeklyTocMeta').innerHTML = `
    <span>Woche: ${esc(w.week_id)}</span>
    <span>Lesezeit: ~${esc(w.reading_time_min || 50)} Min.</span>
    <span>Rohdaten: ${esc(w.raw_items_analyzed || '—')} Items</span>
  `;

  $('#weeklyArticle').innerHTML = `
    <header class="weekly-section">
      <div class="eyebrow-row">
        <span class="mono-badge">WEEKLY DEEP DIVE · ${esc(w.week_id)}</span>
        <span class="mood-badge">${esc(w.date_range || '')}</span>
        <span class="meta-pill">⏱ ~${esc(w.reading_time_min || 50)} Min. Sonntags-Dossier</span>
      </div>
      <h1 class="hero-title">${esc(w.title)}</h1>
      <p class="placeholder-lead" style="margin-bottom:0">${esc(w.subtitle || '')}</p>
    </header>

    <section id="sec-synth" class="weekly-section weekly-prose">
      <h2>1. Executive Synthese der Woche</h2>
      ${(w.executive_synthesis || []).map((p) => `<p>${esc(p)}</p>`).join('')}
    </section>

    <section id="sec-charts" class="weekly-section">
      <h2>2. Daten &amp; Signal-Visualisierung</h2>
      <div class="weekly-charts-grid">
        ${(w.charts || [])
          .map(
            (c, i) => `
            <div class="lens-block">
              <h3>${esc(c.title)}</h3>
              <p style="margin-bottom:10px">${esc(c.subtitle || '')}</p>
              <div class="chart-box"><canvas id="weeklyChart_${i}"></canvas></div>
            </div>`
          )
          .join('')}
      </div>
    </section>

    <section id="sec-shifts" class="weekly-section">
      <h2>3. Tektonische Makro- &amp; Tech-Shifts</h2>
      ${(w.macro_shifts || [])
        .map(
          (m) => `
          <div class="shift-card">
            <span class="mono-badge">${esc(m.category || 'Shift')}</span>
            <h3>${esc(m.title)}</h3>
            <p><strong>These:</strong> ${esc(m.thesis)}</p>
            ${m.deep_analysis ? `<p style="color:var(--text-secondary);line-height:1.7">${esc(m.deep_analysis)}</p>` : ''}
            ${(m.evidence || []).length ? `<ul class="lens-meta-list">${m.evidence.map((e) => `<li>• ${esc(e)}</li>`).join('')}</ul>` : ''}
            ${m.implication ? `<div class="story-why" style="margin-top:12px"><strong>12–24 Monate Ausblick:</strong> ${esc(m.implication)}</div>` : ''}
          </div>`
        )
        .join('')}
    </section>

    <section id="sec-teardowns" class="weekly-section">
      <h2>4. Breakthrough- &amp; Startup-Teardowns</h2>
      ${(w.teardowns || [])
        .map(
          (t) => `
          <div class="teardown-card">
            <div class="story-top">
              <span class="mood-badge">${esc(t.category || 'Teardown')}</span>
              ${t.url ? `<a class="action-btn" href="${esc(t.url)}" target="_blank" rel="noopener noreferrer">Website / Quelle ↗</a>` : ''}
            </div>
            <h3>${esc(t.name)}</h3>
            <p style="color:var(--text-secondary)">${esc(t.tagline || '')}</p>
            <div class="kv-grid">
              <div class="kv-box"><strong>Problem</strong>${esc(t.problem)}</div>
              <div class="kv-box"><strong>Mechanik / Tech</strong>${esc(t.how_it_works)}</div>
              <div class="kv-box"><strong>Business Model &amp; Moat</strong>${esc(t.business_model_and_moat)}</div>
              <div class="kv-box"><strong>Risiken &amp; Kritik</strong>${esc(t.risks_and_critique || '—')}</div>
            </div>
            ${t.founder_lesson ? `<div class="story-why" style="margin-top:12px"><strong>Gründer-Lektion:</strong> ${esc(t.founder_lesson)}</div>` : ''}
          </div>`
        )
        .join('')}
    </section>

    <section id="sec-gaps" class="weekly-section">
      <h2>5. US vs. München &amp; EU Gap Analysis</h2>
      ${(w.us_vs_eu_gaps || [])
        .map(
          (g) => `
          <div class="gap-card">
            <div class="story-top" style="margin-bottom:8px">
              <span class="cat-chip cat-munich_eu">Chance: ${esc(g.opportunity_score || 8)}/10</span>
            </div>
            <div class="kv-grid">
              <div class="kv-box"><strong>🇺🇸 US-Trend</strong>${esc(g.trend_us)}</div>
              <div class="kv-box"><strong>🇪🇺 DACH / EU Realität</strong>${esc(g.eu_dach_reality)}</div>
            </div>
            <div class="story-why" style="margin-top:10px"><strong>🏔️ München / TUM-Vorteil:</strong> ${esc(g.munich_angle)}</div>
          </div>`
        )
        .join('')}
    </section>

    <section id="sec-ideas" class="weekly-section">
      <h2>6. Konkrete Startup-Ideen &amp; 48h-MVPs</h2>
      ${(w.startup_ideas || [])
        .map(
          (idea, idx) => `
          <div class="idea-card">
            <div class="story-top">
              <span class="mono-badge">${esc(idea.sector || 'Startup-Idee')}</span>
              <button class="action-btn btn-weekly-idea" data-idx="${idx}">Deep-Dive Prompt 📋</button>
            </div>
            <h3>${esc(idea.title)}</h3>
            <div class="kv-grid">
              <div class="kv-box"><strong>Zielkunde</strong>${esc(idea.target_customer)}</div>
              <div class="kv-box"><strong>Schmerzpunkt</strong>${esc(idea.pain_point)}</div>
              <div class="kv-box"><strong>Why Now?</strong>${esc(idea.why_now)}</div>
              <div class="kv-box"><strong>48h-MVP Validierung</strong>${esc(idea.mvp_48h)}</div>
            </div>
            ${idea.moat_potential ? `<div class="story-why" style="margin-top:10px"><strong>Moat-Potenzial:</strong> ${esc(idea.moat_potential)}</div>` : ''}
          </div>`
        )
        .join('')}
    </section>

    <section id="sec-reads" class="weekly-section">
      <h2>7. Kuratierte Deep-Reads für Sonntag</h2>
      <div class="radar-grid">
        ${(w.deep_reads || [])
          .map(
            (r) => `
            <a class="radar-item" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">
              <div>
                <div class="radar-title">${esc(r.title)}</div>
                <div class="radar-desc">${esc(r.why_read)}</div>
              </div>
              <span class="mini-tag">${esc(r.source)} · ${esc(r.est_min || 10)}m</span>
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
        idea.deep_dive_prompt || `Validiere und entwirf einen konkreten Prototyp & Go-To-Market-Plan in München/DACH für die Startup-Idee: "${idea.title}" (${idea.pain_point}).`,
        'Startup-Ideen-Prompt kopiert 📋'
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
    ideasEl.innerHTML = '<p style="color:var(--text-muted);font-size:0.86rem">Noch keine eigenen Ideen notiert. Halte oben deine erste fest!</p>';
  } else {
    ideasEl.innerHTML = state.ideas
      .map(
        (idea, idx) => `
        <div class="vault-item">
          <div class="vault-item-head">
            <div>
              <strong>${esc(idea.title)}</strong>
              ${idea.tag ? `<span class="mini-tag" style="margin-left:6px">${esc(idea.tag)}</span>` : ''}
            </div>
            <button class="action-btn btn-del-idea" data-idx="${idx}" title="Löschen">✕</button>
          </div>
          ${idea.notes ? `<p style="margin:0;font-size:0.84rem;color:var(--text-secondary)">${esc(idea.notes)}</p>` : ''}
          <span class="mono-subtle">${esc(idea.created)}</span>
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
    savedEl.innerHTML = '<p style="color:var(--text-muted);font-size:0.86rem">Noch keine Stories gemerkt. Tippe bei einer Story im Daily Briefing auf „☆ Merken“.</p>';
  } else {
    savedEl.innerHTML = state.bookmarks
      .map(
        (b, idx) => `
        <div class="vault-item">
          <div class="vault-item-head">
            <span class="cat-chip cat-${esc(b.category || 'us_tech')}">${esc(b.date || '')}</span>
            <button class="action-btn btn-del-bm" data-idx="${idx}" title="Entfernen">✕</button>
          </div>
          <strong>${esc(b.headline)}</strong>
          ${b.why_it_matters ? `<p style="margin:0;font-size:0.83rem;color:var(--text-secondary)">${esc(b.why_it_matters)}</p>` : ''}
          <div class="story-actions" style="margin-top:4px">
            <button class="action-btn btn-bm-prompt" data-idx="${idx}">Deep Dive 📋</button>
            ${b.source_url ? `<a class="action-btn" href="${esc(b.source_url)}" target="_blank" rel="noopener noreferrer">Quelle ↗</a>` : ''}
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
        copyText(b.deep_dive_prompt || `Analysiere "${b.headline}" (${b.source_url}) aus Gründer-Perspektive.`, 'Prompt kopiert 📋');
      });
    });
  }
}

/* ==================== NAVIGATION & DATA LOADING ==================== */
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
  $$('.mode-btn').forEach((b) => {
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
  initScrollProgress();
  updateVaultBadge();

  // Density buttons
  $$('.density-btn').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.density === state.density);
    btn.addEventListener('click', () => {
      state.density = btn.dataset.density;
      $$('.density-btn').forEach((b) => b.classList.toggle('active', b === btn));
      saveStore();
      renderStories();
    });
  });

  // Top nav
  $$('.mode-btn').forEach((btn) => btn.addEventListener('click', () => switchView(btn.dataset.view)));
  $('#brandHome').addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));

  // Archive select
  $('#archiveSelect').addEventListener('change', (e) => {
    if (state.view === 'daily') loadDaily(e.target.value);
    else if (state.view === 'weekly') loadWeekly(e.target.value);
  });

  // Search & high signal
  $('#storySearch').addEventListener('input', (e) => {
    state.searchQuery = e.target.value;
    renderStories();
  });

  $('#highSignalToggle').addEventListener('click', (e) => {
    state.highSignalOnly = !state.highSignalOnly;
    e.currentTarget.classList.toggle('active', state.highSignalOnly);
    e.currentTarget.setAttribute('aria-pressed', String(state.highSignalOnly));
    renderStories();
  });

  $('#resetFiltersBtn').addEventListener('click', () => {
    state.categoryFilter = 'all';
    state.highSignalOnly = false;
    state.searchQuery = '';
    $('#storySearch').value = '';
    $('#highSignalToggle').classList.remove('active');
    renderCategoryFilters(state.currentDaily?.stories || []);
    renderStories();
  });

  // Weekly placeholder copy prompt
  $('#copyWeeklyPromptBtn').addEventListener('click', () => {
    copyText(
      'Erstelle bitte jetzt den Founder Pulse Weekly Deep Dive gemäß prompts/weekly_deep_dive.md im Ordner c:\\Users\\elena\\Antigravity\\founder-pulse.',
      'Weekly Deep-Dive Befehl kopiert 📋'
    );
  });

  // Idea form & export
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
    showToast('Startup-Idee gespeichert ✍️');
  });

  $('#exportVaultBtn').addEventListener('click', () => {
    const lines = ['# Founder Pulse — Meine Ideen & Merkliste\n'];
    if (state.ideas.length) {
      lines.push('## Eigene Startup-Ideen');
      state.ideas.forEach((i) => lines.push(`- **${i.title}** ${i.tag ? `(${i.tag})` : ''}: ${i.notes || '—'}`));
      lines.push('');
    }
    if (state.bookmarks.length) {
      lines.push('## Gemerkte Stories');
      state.bookmarks.forEach((b) => lines.push(`- [${b.date}] **${b.headline}** — ${b.why_it_matters || ''} (${b.source_url || ''})`));
    }
    copyText(lines.join('\n'), 'Komplette Merkliste als Markdown kopiert 📋');
  });

  // Load manifest
  try {
    const res = await fetch(`data/index.json?t=${Date.now()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.manifest = await res.json();
    $('#loadingState').classList.add('hidden');
    if (state.manifest.updated_at) {
      const dt = new Date(state.manifest.updated_at);
      $('#footerUpdated').textContent = `Stand: ${dt.toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' })}`;
    }
    await switchView('daily');
  } catch (err) {
    $('#loadingState').classList.add('hidden');
    $('#errorState').classList.remove('hidden');
    $('#errorMsg').textContent = `Manifest data/index.json konnte nicht geladen werden (${err.message}).`;
  }
}

document.addEventListener('DOMContentLoaded', init);
