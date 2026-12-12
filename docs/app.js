/* Founder Pulse v3: reader app.
   Schema 2 issues (explainers, profile, briefs) render natively; schema 1 issues still render in a simpler form. */

'use strict';

const CAT = {
  us_tech: 'US-Tech & KI',
  munich_eu: 'München & Europa',
  economy: 'Wirtschaft',
  world: 'Welt',
};

const FACT_LABELS = {
  founded: 'Gegründet',
  hq: 'Sitz',
  founders: 'Gründer',
  funding: 'Finanzierung',
  business_model: 'Geschäftsmodell',
  employees: 'Mitarbeitende',
};

/* Reusable spot illustrations (generated once with ChatGPT, two-ink screen-print style).
   Leave a key out and the page simply shows no image. */
const SPOTS = {
  us_tech: 'assets/spots/us_tech.webp',
  munich_eu: 'assets/spots/munich_eu.webp',
  economy: 'assets/spots/economy.webp',
  world: 'assets/spots/world.webp',
  profile: 'assets/spots/profile.webp',
};

const ICON = {
  bookmark: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 21l-6-4.5L6 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z"/></svg>',
  copy: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4.5A1.5 1.5 0 0 1 3 13.5v-9A1.5 1.5 0 0 1 4.5 3h9A1.5 1.5 0 0 1 15 4.5V5"/></svg>',
  check: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>',
  bulb: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.4 1 1.1 1 1.8V16h5v-.3c0-.7.4-1.4 1-1.8A6 6 0 0 0 12 3Z"/></svg>',
  chevron: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
  up: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 15 6-6 6 6"/></svg>',
  left: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 6-6 6 6 6"/></svg>',
  headphones: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/></svg>',
  download: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/></svg>',
};

/* ------------------------------------------------------------ storage (never fatal) */
const KEYS = {
  theme: 'fp_theme',
  read: 'fp_read_ids',
  bookmarks: 'fp_bookmarks',
  ideas: 'fp_ideas',
  audioPos: 'fp_audio_pos',
  audioRate: 'fp_audio_rate',
};

function loadJSON(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch (e) {
    return fallback;
  }
}
function saveJSON(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* private mode: keep in memory */ }
}

const state = {
  manifest: null,
  cache: new Map(),
  view: 'daily',
  daily: null,
  weekly: null,
  read: new Set(loadJSON(KEYS.read, [])),
  bookmarks: loadJSON(KEYS.bookmarks, []),
  ideas: loadJSON(KEYS.ideas, []),
  observers: [],
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

/* ------------------------------------------------------------ helpers */
function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function paras(text) {
  return String(text || '')
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean)
    .map((p) => `<p>${esc(p)}</p>`)
    .join('');
}

const arr = (x) => (Array.isArray(x) ? x : []);
const minutes = (x, fallback) => (Number.isFinite(Number(x)) && Number(x) > 0 ? Math.round(Number(x)) : fallback);

function safeUrl(url) {
  return /^https?:\/\//i.test(url || '') ? url : '#';
}

function parseDate(iso) {
  const [y, m, d] = String(iso).split('-').map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}
function longDate(iso) {
  return parseDate(iso).toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
}
function shortDate(iso) {
  return parseDate(iso).toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'short' });
}
function numberWord(n) {
  return ['null', 'eine', 'zwei', 'drei', 'vier', 'fünf', 'sechs', 'sieben', 'acht', 'neun', 'zehn', 'elf', 'zwölf'][n] ?? String(n);
}

let toastTimer;
function toast(msg) {
  const el = $('#toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 2600);
}

async function copyText(text, msg) {
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (err) { /* ignore */ }
    ta.remove();
  }
  toast(msg);
}

function setStatus(msg) {
  $('#status').textContent = msg || '';
}

/* ------------------------------------------------------------ theme */
function effectiveTheme() {
  const set = document.documentElement.dataset.theme;
  if (set === 'light' || set === 'dark') return set;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}
function initTheme() {
  $('#themeToggle').addEventListener('click', () => {
    const next = effectiveTheme() === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem(KEYS.theme, next); } catch (e) { /* ignore */ }
  });
}

/* ------------------------------------------------------------ data */
async function fetchJSON(path) {
  if (state.cache.has(path)) return state.cache.get(path);
  const res = await fetch(`${path}?t=${Date.now()}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  const data = await res.json();
  state.cache.set(path, data);
  return data;
}

/* ------------------------------------------------------------ shared fragments */
function catLabel(cat) {
  return `<span class="cat"><span class="dot dot--${esc(cat)}" aria-hidden="true"></span>${esc(CAT[cat] || cat || 'Meldung')}</span>`;
}

function spotImg(key, size = 64) {
  const src = SPOTS[key];
  return src ? `<img class="spot" src="${esc(src)}" alt="" width="${size}" height="${size}" loading="lazy" decoding="async">` : '';
}

function factsHtml(facts) {
  const rows = Object.entries(facts || {}).filter(([k, v]) => FACT_LABELS[k] && v);
  if (!rows.length) return '';
  return `<dl class="facts">${rows.map(([k, v]) => `<div${k === 'business_model' || v.length > 70 ? ' class="wide"' : ''}><dt>${FACT_LABELS[k]}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>`;
}

function sourcesHtml(sources) {
  const list = arr(sources).filter((s) => s && s.url);
  if (!list.length) return '';
  const links = list.map((s) => {
    const disc = s.discussion_url
      ? ` <a class="disc" href="${esc(safeUrl(s.discussion_url))}" target="_blank" rel="noopener noreferrer">(Diskussion)</a>`
      : '';
    return `<a href="${esc(safeUrl(s.url))}" target="_blank" rel="noopener noreferrer">${esc(s.name || 'Quelle')}</a>${disc}`;
  });
  return `<div class="sources"><span class="sources-label">${list.length > 1 ? 'Quellen' : 'Quelle'}</span>${links.join('<span class="sep" aria-hidden="true">/</span>')}</div>`;
}

function actionsHtml(uid, { prompt = '', compact = false } = {}) {
  const saved = state.bookmarks.some((b) => b.uid === uid);
  const read = state.read.has(uid);
  return `<div class="actions">
    <button class="btn" data-act="save" data-uid="${esc(uid)}" aria-pressed="${saved}">${ICON.bookmark}<span>${saved ? 'Gemerkt' : 'Merken'}</span></button>
    ${prompt ? `<button class="btn" data-act="prompt" data-uid="${esc(uid)}">${ICON.copy}<span>${compact ? 'Prompt' : 'Recherche-Prompt kopieren'}</span></button>` : ''}
    <button class="btn" data-act="read" data-uid="${esc(uid)}" aria-pressed="${read}">${ICON.check}<span>${read ? 'Gelesen' : 'Als gelesen markieren'}</span></button>
  </div>`;
}

/* ------------------------------------------------------------ podcast player */
function fmtClock(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, '0')}`;
}

function podcastHtml(audio, issue) {
  const voices = arr(audio.voices).length ? audio.voices.join(' & ') : 'Lukas & Maya';
  const dur = audio.duration_sec ? fmtClock(audio.duration_sec) : `~${minutes(audio.duration_min, 15)} Min.`;
  const size = audio.size_mb ? ` · ${esc(audio.size_mb)} MB` : '';
  const chaps = arr(audio.chapters);
  const chapHtml = chaps.length
    ? `<div class="pod-chapters" role="group" aria-label="Kapitel">${chaps
        .map(
          (c, i) =>
            `<button type="button" class="pod-chap${i === 0 ? ' is-current' : ''}" data-pod-seek="${Number(c.start_sec) || 0}"><span>${esc(c.title)}</span><span class="pod-chap-t">${fmtClock(c.start_sec)}</span></button>`
        )
        .join('')}</div>`
    : '';

  return `<section class="podcast" id="s-podcast" aria-label="Ausgabe als Podcast anhören" data-pod-date="${esc(issue.date)}">
    <div class="pod-top">
      <button type="button" class="pod-play" data-pod-toggle aria-label="Podcast abspielen">
        <svg class="ico-play" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>
        <svg class="ico-pause" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/></svg>
      </button>
      <div class="pod-info">
        <div class="pod-kicker">${ICON.headphones}<span>Audio-Briefing</span></div>
        <div class="pod-title">Ausgabe anhören</div>
        <div class="pod-sub">${esc(voices)} · ${esc(dur)}${size}</div>
      </div>
      <div class="pod-ctrls">
        <button type="button" class="pod-pill" data-pod-skip="-15" aria-label="15 Sekunden zurück">−15s</button>
        <button type="button" class="pod-pill" data-pod-skip="15" aria-label="15 Sekunden vor">+15s</button>
        <button type="button" class="pod-pill" data-pod-rate aria-label="Wiedergabegeschwindigkeit">1×</button>
        <a class="pod-pill" href="${esc(audio.path)}" download="founder-pulse-${esc(issue.date)}.mp3" title="MP3 für unterwegs herunterladen" aria-label="MP3 herunterladen">${ICON.download}</a>
      </div>
    </div>
    <div class="pod-progress">
      <span class="pod-time" data-pod-cur>0:00</span>
      <input class="pod-seek" type="range" min="0" max="${Number(audio.duration_sec) || 100}" value="0" step="1" aria-label="Wiedergabeposition" />
      <span class="pod-time" data-pod-dur>${esc(dur)}</span>
    </div>
    ${chapHtml}
    <p class="pod-error" data-pod-err hidden></p>
    <audio preload="metadata" src="${esc(audio.path)}"></audio>
  </section>`;
}

let activeAudioEl = null;

function stopActiveAudio() {
  if (activeAudioEl) {
    try { activeAudioEl.pause(); } catch (e) { /* ignore */ }
    activeAudioEl = null;
  }
}

function initPodcastPlayer(container, issue) {
  const root = $('#s-podcast', container);
  if (!root || !issue?.audio) return;
  const audio = $('audio', root);
  const toggleBtn = $('[data-pod-toggle]', root);
  const seek = $('.pod-seek', root);
  const curEl = $('[data-pod-cur]', root);
  const durEl = $('[data-pod-dur]', root);
  const rateBtn = $('[data-pod-rate]', root);
  const errEl = $('[data-pod-err]', root);
  const chapBtns = $$('[data-pod-seek]', root);

  const rates = [1, 1.25, 1.5, 1.75];
  let rateIdx = Math.max(0, rates.indexOf(Number(loadJSON(KEYS.audioRate, 1))));
  const applyRate = () => {
    const r = rates[rateIdx] || 1;
    audio.playbackRate = r;
    rateBtn.textContent = `${r}×`;
  };
  applyRate();

  const savedPositions = loadJSON(KEYS.audioPos, {});
  const savedSec = Number(savedPositions[issue.date] || 0);
  const savePos = () => {
    const map = loadJSON(KEYS.audioPos, {});
    map[issue.date] = Math.floor(audio.currentTime || 0);
    // Keep last 14 saved positions
    const keys = Object.keys(map).sort().reverse().slice(0, 14);
    const trimmed = {};
    keys.forEach((k) => { trimmed[k] = map[k]; });
    saveJSON(KEYS.audioPos, trimmed);
  };

  const updateChapters = (t) => {
    if (!chapBtns.length) return;
    let activeIdx = 0;
    chapBtns.forEach((btn, idx) => {
      if (t >= Number(btn.dataset.podSeek || 0) - 0.5) activeIdx = idx;
    });
    chapBtns.forEach((btn, idx) => btn.classList.toggle('is-current', idx === activeIdx));
  };

  const syncUi = () => {
    const cur = audio.currentTime || 0;
    const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : (Number(issue.audio.duration_sec) || 0);
    if (dur > 0) {
      seek.max = Math.floor(dur);
      durEl.textContent = fmtClock(dur);
    }
    seek.value = Math.floor(cur);
    curEl.textContent = fmtClock(cur);
    updateChapters(cur);
  };

  const setMediaSession = () => {
    if (!('mediaSession' in navigator)) return;
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: issue.headline_of_day || `Founder Pulse ${issue.date}`,
        artist: 'Founder Pulse · Lukas & Maya',
        album: longDate(issue.date),
      });
      navigator.mediaSession.setActionHandler('play', () => audio.play().catch(() => {}));
      navigator.mediaSession.setActionHandler('pause', () => audio.pause());
      navigator.mediaSession.setActionHandler('seekbackward', () => { audio.currentTime = Math.max(0, audio.currentTime - 15); });
      navigator.mediaSession.setActionHandler('seekforward', () => { audio.currentTime = Math.min(audio.duration || 0, audio.currentTime + 15); });
      navigator.mediaSession.setActionHandler('seekto', (d) => { if (d.seekTime != null) audio.currentTime = d.seekTime; });
    } catch (e) { /* ignore unsupported handlers */ }
  };

  audio.addEventListener('loadedmetadata', () => {
    if (savedSec > 5 && Number.isFinite(audio.duration) && savedSec < audio.duration - 15) {
      audio.currentTime = savedSec;
    }
    syncUi();
  });

  let lastSavedTick = 0;
  audio.addEventListener('timeupdate', () => {
    syncUi();
    if (Math.abs((audio.currentTime || 0) - lastSavedTick) >= 5) {
      lastSavedTick = audio.currentTime || 0;
      savePos();
    }
  });

  audio.addEventListener('play', () => {
    activeAudioEl = audio;
    root.classList.add('is-playing');
    toggleBtn.setAttribute('aria-label', 'Podcast pausieren');
    setMediaSession();
  });

  audio.addEventListener('pause', () => {
    root.classList.remove('is-playing');
    toggleBtn.setAttribute('aria-label', 'Podcast abspielen');
    savePos();
  });

  audio.addEventListener('ended', () => {
    root.classList.remove('is-playing');
    toggleBtn.setAttribute('aria-label', 'Podcast abspielen');
    const map = loadJSON(KEYS.audioPos, {});
    delete map[issue.date];
    saveJSON(KEYS.audioPos, map);
  });

  audio.addEventListener('error', () => {
    errEl.textContent = 'Audiodatei konnte gerade nicht geladen werden.';
    errEl.hidden = false;
  });

  toggleBtn.addEventListener('click', () => {
    if (audio.paused) audio.play().catch(() => {});
    else audio.pause();
  });

  $$('[data-pod-skip]', root).forEach((btn) => {
    btn.addEventListener('click', () => {
      const delta = Number(btn.dataset.podSkip || 0);
      const max = Number.isFinite(audio.duration) ? audio.duration : (Number(issue.audio.duration_sec) || 0);
      audio.currentTime = Math.max(0, Math.min(max || Infinity, (audio.currentTime || 0) + delta));
      syncUi();
    });
  });

  rateBtn.addEventListener('click', () => {
    rateIdx = (rateIdx + 1) % rates.length;
    applyRate();
    saveJSON(KEYS.audioRate, rates[rateIdx]);
  });

  seek.addEventListener('input', () => {
    audio.currentTime = Number(seek.value || 0);
    syncUi();
  });

  chapBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      audio.currentTime = Number(btn.dataset.podSeek || 0);
      syncUi();
      if (audio.paused) audio.play().catch(() => {});
    });
  });
}

/* A registry of the stories on the current page, so buttons can find their data. */
let storyIndex = new Map();
function register(uid, data) {
  storyIndex.set(uid, data);
}

/* ------------------------------------------------------------ daily: schema 2 */
function renderIssueV2(d) {
  const date = d.date;
  const ex = arr(d.explainers);
  const briefs = arr(d.briefs);
  const sixty = arr(d.in_60_seconds);
  const radar = arr(d.radar);
  const profile = d.profile;

  const parts = [];
  const counts = [`${numberWord(ex.length)} Themen ausführlich erklärt`];
  if (profile) counts.push('ein Startup im Profil');
  counts.push(`${numberWord(briefs.length)} kurze Meldungen`);
  const countText = counts.length > 2 ? `${counts.slice(0, -1).join(', ')} und ${counts.at(-1)}` : counts.join(' und ');

  parts.push(`<header class="issue-head">
    <p class="issue-date">${esc(longDate(date))}</p>
    <h1 class="issue-title">${esc(d.headline_of_day)}</h1>
    <p class="issue-meta">Etwa ${minutes(d.reading_time_min, 8)} Minuten Lesezeit: ${esc(countText)}.</p>
  </header>`);

  if (d.audio && d.audio.path) {
    parts.push(podcastHtml(d.audio, d));
  }

  const titleOf = (ref) => {
    const hit = ex.find((e) => e.id === ref) || briefs.find((b) => b.id === ref);
    if (hit) return hit.headline;
    if (profile && ref === 'p1') return `Profil: ${profile.name}`;
    return '';
  };

  if (sixty.length) {
    const items = sixty.map((pt) => {
      const target = pt.ref ? (ex.find((e) => e.id === pt.ref) || briefs.find((b) => b.id === pt.ref)) : null;
      const cat = target?.category || (pt.ref === 'p1' ? profile?.category : '') || '';
      const jump = pt.ref && titleOf(pt.ref) ? ` <button class="jump" data-jump="s-${esc(pt.ref)}">Mehr dazu</button>` : '';
      return `<li><span class="dot dot--${esc(cat)}" aria-hidden="true"></span><p>${esc(pt.text)}${jump}</p></li>`;
    }).join('');
    parts.push(`<section class="sixty section" id="s-sixty" aria-labelledby="h-sixty">
      <h2 class="block-title" id="h-sixty">Der Tag in 60 Sekunden</h2><ul>${items}</ul></section>`);
  }

  if (ex.length) {
    parts.push(`<section class="section" id="s-explained" aria-labelledby="h-explained">
      <h2 class="section-title" id="h-explained">Ausführlich erklärt</h2>
      <p class="section-lede">Drei Themen des Tages, jeweils mit Hintergrund: wer dahintersteckt, wie es dazu kam und warum es zählt.</p>
      ${ex.map((e) => explainerHtml(e, date)).join('')}
    </section>`);
  }

  if (profile) parts.push(profileHtml(profile, date));

  if (briefs.length) {
    parts.push(`<section class="section" id="s-briefs" aria-labelledby="h-briefs">
      <h2 class="section-title" id="h-briefs">Kurz notiert</h2>
      <p class="section-lede">Weitere Meldungen, jeweils mit dem Wichtigsten in zwei, drei Sätzen.</p>
      <ol class="briefs">${briefs.map((b) => briefHtml(b, date)).join('')}</ol>
    </section>`);
  }

  if (d.idea) {
    const basis = arr(d.idea.based_on)
      .filter((ref) => titleOf(ref))
      .map((ref) => `<button class="jump" data-jump="s-${esc(ref)}">${esc(titleOf(ref))}</button>`);
    parts.push(`<section class="section" id="s-idea" aria-labelledby="h-idea">
      <h2 class="section-title" id="h-idea">Idee des Tages</h2>
      <p class="section-lede">Eine Gründungsidee, die sich aus den heutigen Meldungen ableiten lässt.</p>
      <div class="idea">
        <h3 class="idea-title">${esc(d.idea.title)}</h3>
        <dl>
          <div><dt>Das Problem</dt><dd>${esc(d.idea.problem)}</dd></div>
          <div><dt>Warum gerade jetzt</dt><dd>${esc(d.idea.why_now)}</dd></div>
          <div><dt>So testest du es diese Woche</dt><dd>${esc(d.idea.first_test)}</dd></div>
        </dl>
        ${basis.length ? `<p class="idea-basis">Abgeleitet aus: ${basis.join(', ')}</p>` : ''}
      </div>
    </section>`);
  }

  if (radar.length) parts.push(radarHtml(radar));
  parts.push(issueEnd(date));

  const toc = [
    { group: 'Überblick' },
    { id: 's-podcast', text: 'Als Podcast anhören', when: Boolean(d.audio && d.audio.path) },
    { id: 's-sixty', text: 'Der Tag in 60 Sekunden', when: sixty.length },
    { group: 'Ausführlich erklärt', when: ex.length },
    ...ex.map((e) => ({ id: `s-${e.id}`, text: e.headline, cat: e.category, uid: `${date}:${e.id}` })),
    { group: 'Startup im Profil', when: profile },
    ...(profile ? [{ id: 's-p1', text: profile.name, cat: profile.category, uid: `${date}:p1` }] : []),
    { group: 'Kurz notiert', when: briefs.length },
    ...briefs.map((b) => ({ id: `s-${b.id}`, text: b.headline, cat: b.category, uid: `${date}:${b.id}` })),
    { group: 'Zum Schluss', when: d.idea || radar.length },
    { id: 's-idea', text: 'Idee des Tages', when: d.idea },
    { id: 's-radar', text: 'Fundstücke für Builder', when: radar.length },
  ].filter((t) => t.when === undefined || t.when);

  return { html: parts.join(''), toc };
}

function explainerHtml(e, date) {
  const uid = `${date}:${e.id}`;
  register(uid, { date, headline: e.headline, summary: e.gist, url: e.sources?.[0]?.url, prompt: e.deep_dive_prompt });
  const terms = arr(e.terms).filter((t) => t.term && t.explanation);
  return `<article class="explainer story" id="s-${esc(e.id)}" data-uid="${esc(uid)}">
    <div class="ex-head">${spotImg(e.category)}
      <div class="ex-labels">${catLabel(e.category)}${e.kicker ? `<span class="ex-topic">${esc(e.kicker)}</span>` : ''}</div>
    </div>
    <h2 class="ex-title">${esc(e.headline)}</h2>
    ${e.follow_up && /^\d{4}-\d{2}-\d{2}$/.test(e.follow_up.date || '') ? `<p class="follow-up">Fortsetzung von <a href="#/heute/${esc(e.follow_up.date)}">${esc(e.follow_up.headline)}</a> (${esc(shortDate(e.follow_up.date))})</p>` : ''}
    <p class="ex-gist"><strong>Kurz gesagt:</strong> ${esc(e.gist)}</p>
    <h3>Was ist passiert?</h3>
    ${paras(e.what_happened)}
    ${e.who ? `<aside class="who" aria-label="Wer steckt dahinter">
      <span class="who-label">Wer steckt dahinter?</span>
      <h3>${esc(e.who.name)}</h3>
      ${paras(e.who.description)}
      ${factsHtml(e.who.facts)}
    </aside>` : ''}
    <h3>Wie kam es dazu?</h3>
    ${paras(e.backstory)}
    <h3>Warum ist das wichtig?</h3>
    ${paras(e.why_it_matters)}
    ${e.counterpoint ? `<div class="counterpoint"><h3>Die Gegenposition</h3>${paras(e.counterpoint)}</div>` : ''}
    <div class="takeaway"><h3>${ICON.bulb}Was du daraus mitnehmen kannst</h3>${paras(e.takeaway)}</div>
    ${terms.length ? `<div class="terms"><h3>Begriffe kurz erklärt</h3><dl>${terms.map((t) => `<div><dt>${esc(t.term)}</dt><dd>${esc(t.explanation)}</dd></div>`).join('')}</dl></div>` : ''}
    <footer class="story-foot">${sourcesHtml(e.sources)}${actionsHtml(uid, { prompt: e.deep_dive_prompt })}</footer>
  </article>`;
}

function profileHtml(p, date) {
  const uid = `${date}:p1`;
  const prompt = `Mach ein Startup-Teardown von ${p.name}: Problem, Produkt, Kunden, Geschäftsmodell, Wettbewerb in Europa und den USA, Risiken. Was kann ein junger Gründer in München davon lernen?`;
  register(uid, { date, headline: `Profil: ${p.name}`, summary: p.one_liner, url: p.sources?.[0]?.url, prompt });
  const block = (title, text) => (text ? `<h3>${title}</h3>${paras(text)}` : '');
  return `<section class="section" id="s-p1" aria-labelledby="h-profile">
    <h2 class="section-title" id="h-profile">Startup im Profil</h2>
    <p class="section-lede">Ein Unternehmen aus den heutigen Meldungen, einmal von Grund auf erklärt.</p>
    <article class="profile story" data-uid="${esc(uid)}">
      <div class="profile-head">${spotImg('profile', 64)}
        <div><div style="margin-bottom:6px">${catLabel(p.category)}</div>
          <h3 class="profile-name" style="margin:0 0 6px">${esc(p.name)}</h3>
          <p class="profile-oneliner">${esc(p.one_liner)}</p></div>
      </div>
      ${factsHtml(p.facts)}
      ${block('Das Problem', p.problem)}
      ${block('Was sie bauen', p.product)}
      ${block('Wer zahlt und womit sie Geld verdienen', p.customers_and_money)}
      ${block('Warum das gerade jetzt funktioniert', p.why_now)}
      ${block('Offene Fragen', p.open_questions)}
      <footer class="story-foot">${sourcesHtml(p.sources)}${actionsHtml(uid, { prompt })}</footer>
    </article>
  </section>`;
}

function briefHtml(b, date) {
  const uid = `${date}:${b.id}`;
  register(uid, { date, headline: b.headline, summary: b.text, url: b.sources?.[0]?.url, prompt: '' });
  return `<li class="brief story" id="s-${esc(b.id)}" data-uid="${esc(uid)}">
    ${catLabel(b.category)}
    <h3 class="brief-title">${esc(b.headline)}</h3>
    ${paras(b.text)}
    <div class="story-foot">${sourcesHtml(b.sources)}${actionsHtml(uid, { compact: true })}</div>
  </li>`;
}

function radarHtml(items) {
  return `<section class="section" id="s-radar" aria-labelledby="h-radar">
    <h2 class="section-title" id="h-radar">Fundstücke für Builder</h2>
    <p class="section-lede">Neue Werkzeuge, Repos und Launches, die heute auffielen.</p>
    <ul class="radar">${items.map((r) => `<li>
      <a href="${esc(safeUrl(r.url))}" target="_blank" rel="noopener noreferrer">${esc(r.title)}</a>
      ${r.via || r.tag ? `<span class="radar-via">${esc(r.via || r.tag)}</span>` : ''}
      <p>${esc(r.one_liner)}</p>
    </li>`).join('')}</ul>
  </section>`;
}

function issueEnd(date) {
  const list = state.manifest?.daily || [];
  const idx = list.findIndex((e) => e.date === date);
  const older = idx >= 0 ? list[idx + 1] : null;
  return `<footer class="issue-end">
    <p>Das war die Ausgabe vom ${esc(longDate(date))}.</p>
    <div class="actions">
      ${older ? `<a class="btn" href="#/heute/${esc(older.date)}">${ICON.left}<span>Vorherige Ausgabe</span></a>` : ''}
      <button class="btn" data-act="top">${ICON.up}<span>Nach oben</span></button>
    </div>
  </footer>`;
}

/* ------------------------------------------------------------ daily: schema 1 (legacy) */
function renderIssueV1(d) {
  const date = d.date;
  const stories = d.stories || [];
  const parts = [`<header class="issue-head">
    <p class="issue-date">${esc(longDate(date))}</p>
    <h1 class="issue-title">${esc(d.mood_tag || 'Tagesausgabe')}</h1>
    <p class="issue-meta">Etwa ${minutes(d.reading_time_min, 6)} Minuten Lesezeit: ${numberWord(stories.length)} Meldungen.</p>
    <p class="legacy-note">Diese Ausgabe stammt aus dem alten Format, deshalb fehlen hier die ausführlichen Erklärungen.</p>
  </header>`];

  if (arr(d.executive_pulse).length) {
    parts.push(`<section class="sixty section" id="s-sixty" aria-labelledby="h-sixty">
      <h2 class="block-title" id="h-sixty">Der Tag in 60 Sekunden</h2>
      <ul>${d.executive_pulse.map((p) => `<li><span class="dot dot--${esc(p.category)}" aria-hidden="true"></span><p>${esc(p.text)}${p.source_url ? ` <a href="${esc(safeUrl(p.source_url))}" target="_blank" rel="noopener noreferrer">${esc(p.source_name || 'Quelle')}</a>` : ''}</p></li>`).join('')}</ul>
    </section>`);
  }

  parts.push(`<section class="section" id="s-briefs" aria-labelledby="h-briefs">
    <h2 class="section-title" id="h-briefs">Meldungen</h2>
    <ol class="briefs">${stories.map((s) => {
      const uid = `${date}:${s.id}`;
      const sources = s.sources?.length ? s.sources : (s.source_url ? [{ name: s.source_name, url: s.source_url }] : []);
      register(uid, { date, headline: s.headline, summary: s.tldr, url: sources[0]?.url, prompt: s.deep_dive_prompt });
      return `<li class="brief story" id="s-${esc(s.id)}" data-uid="${esc(uid)}">
        ${catLabel(s.category)}
        <h3 class="brief-title">${esc(s.headline)}</h3>
        ${paras(s.tldr)}
        ${s.why_it_matters ? `<p class="brief-legacy-why"><strong>Warum wichtig:</strong> ${esc(s.why_it_matters)}</p>` : ''}
        ${s.details ? `<details class="more"><summary>Mehr Kontext ${ICON.chevron}</summary>${paras(s.details)}</details>` : ''}
        <div class="story-foot">${sourcesHtml(sources)}${actionsHtml(uid, { prompt: s.deep_dive_prompt, compact: true })}</div>
      </li>`;
    }).join('')}</ol>
  </section>`);

  const lens = d.founder_lens || {};
  if (lens.opportunity_radar) {
    const o = lens.opportunity_radar;
    parts.push(`<section class="section" id="s-idea" aria-labelledby="h-idea">
      <h2 class="section-title" id="h-idea">Idee des Tages</h2>
      ${lens.cross_connection ? `<p class="section-lede">${esc(lens.cross_connection.analysis)}</p>` : ''}
      <div class="idea"><h3 class="idea-title">${esc(o.title)}</h3><dl>
        <div><dt>Das Problem</dt><dd>${esc(o.problem)}</dd></div>
        <div><dt>Was es jetzt möglich macht</dt><dd>${esc(o.enabler)}</dd></div>
        <div><dt>Ansatz</dt><dd>${esc(o.hypothesis)}</dd></div>
      </dl></div>
    </section>`);
  }
  if (arr(d.quick_radar).length) parts.push(radarHtml(d.quick_radar));
  parts.push(issueEnd(date));

  const toc = [
    { id: 's-sixty', text: 'Der Tag in 60 Sekunden', when: arr(d.executive_pulse).length },
    { group: 'Meldungen' },
    ...stories.map((s) => ({ id: `s-${s.id}`, text: s.headline, cat: s.category, uid: `${date}:${s.id}` })),
    { group: 'Zum Schluss' },
    { id: 's-idea', text: 'Idee des Tages', when: lens.opportunity_radar },
    { id: 's-radar', text: 'Fundstücke für Builder', when: arr(d.quick_radar).length },
  ].filter((t) => t.when === undefined || t.when);
  return { html: parts.join(''), toc };
}

/* ------------------------------------------------------------ table of contents + reading progress */
function tocHtml(toc) {
  return toc.map((t) => {
    if (t.group) return `<div class="toc-group">${esc(t.group)}</div>`;
    const read = t.uid && state.read.has(t.uid) ? ' is-read' : '';
    return `<a class="toc-link${read}" href="#" data-jump="${esc(t.id)}" ${t.uid ? `data-uid="${esc(t.uid)}"` : ''}>
      ${t.cat ? `<span class="dot dot--${esc(t.cat)}" aria-hidden="true"></span>` : ''}
      <span class="toc-text">${esc(t.text)}</span>
      ${t.uid ? `<svg class="tick" viewBox="0 0 24 24" aria-label="gelesen"><path d="M20 6 9 17l-5-5"/></svg>` : ''}
    </a>`;
  }).join('') + '<p class="toc-progress-label" data-progress-label></p>';
}

function updateProgress() {
  const uids = $$('#dailyIssue .story').map((el) => el.dataset.uid);
  const done = uids.filter((u) => state.read.has(u)).length;
  const pct = uids.length ? Math.round((done / uids.length) * 100) : 0;
  const bar = $('[data-progress-bar]');
  if (bar) bar.style.width = `${pct}%`;
  const label = `${done} von ${uids.length} gelesen`;
  $$('[data-progress-text], [data-progress-label]').forEach((el) => { el.textContent = label; });
  $$('#dailyToc .toc-link[data-uid]').forEach((a) => a.classList.toggle('is-read', state.read.has(a.dataset.uid)));
}

function setRead(uid, value) {
  if (value) state.read.add(uid); else state.read.delete(uid);
  const arr = [...state.read].slice(-800);
  state.read = new Set(arr);
  saveJSON(KEYS.read, arr);
  $$(`[data-act="read"][data-uid="${CSS.escape(uid)}"]`).forEach((btn) => {
    btn.setAttribute('aria-pressed', String(value));
    btn.querySelector('span').textContent = value ? 'Gelesen' : 'Als gelesen markieren';
  });
  updateProgress();
}

function disconnectObservers() {
  state.observers.forEach((o) => o.disconnect());
  state.observers = [];
}

function observe(issueEl, tocEl) {
  disconnectObservers();
  if (!('IntersectionObserver' in window)) return;

  // Highlight the section currently being read.
  const links = new Map($$('.toc-link', tocEl).map((a) => [a.dataset.jump, a]));
  const targets = [...links.keys()].map((id) => document.getElementById(id)).filter(Boolean);
  const visible = new Set();
  const spy = new IntersectionObserver((entries) => {
    entries.forEach((en) => (en.isIntersecting ? visible.add(en.target.id) : visible.delete(en.target.id)));
    const current = [...targets].reverse().find((t) => visible.has(t.id));
    links.forEach((a, id) => a.classList.toggle('is-active', current?.id === id));
  }, { rootMargin: '-25% 0px -60% 0px' });
  targets.forEach((t) => spy.observe(t));
  state.observers.push(spy);

  // A story counts as read once its last line stays on screen for a moment (fast scrolling past does not count).
  const ends = $$('.story', issueEl).map((story) => {
    let marker = story.querySelector(':scope > .read-marker');
    if (!marker) {
      marker = document.createElement('span');
      marker.className = 'read-marker';
      marker.setAttribute('aria-hidden', 'true');
      marker.dataset.uid = story.dataset.uid;
      story.appendChild(marker);
    }
    return marker;
  });
  const timers = new Map();
  const reader = new IntersectionObserver((entries) => {
    entries.forEach((en) => {
      const uid = en.target.dataset.uid;
      if (en.isIntersecting && !state.read.has(uid)) {
        timers.set(uid, setTimeout(() => { setRead(uid, true); reader.unobserve(en.target); }, 1500));
      } else {
        clearTimeout(timers.get(uid));
        timers.delete(uid);
      }
    });
  }, { rootMargin: '0px 0px -15% 0px' });
  ends.forEach((m) => reader.observe(m));
  state.observers.push({ disconnect: () => { reader.disconnect(); timers.forEach(clearTimeout); } });
}

/* Desktop: the contents list is a permanent sidebar. Narrow screens: a collapsible bar. */
const wideToc = window.matchMedia('(min-width: 1081px)');
function syncTocMode() {
  $$('.toc-box').forEach((box) => { box.open = wideToc.matches; });
}

function jumpTo(id) {
  const el = document.getElementById(id);
  if (!el) return;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  if (!wideToc.matches) $$('.toc-box').forEach((box) => { box.open = false; });
}

/* ------------------------------------------------------------ weekly */
function barsHtml(chart) {
  const labels = arr(chart.labels);
  const sets = arr(chart.datasets).filter((s) => s && typeof s === 'object').slice(0, 2);
  const max = Math.max(1, ...sets.flatMap((s) => arr(s.data).map(Number).filter((n) => !Number.isNaN(n))));
  const rows = labels.map((label, i) => `<div class="bar-row">
    <span class="bar-label">${esc(label)}</span>
    <span class="bar-tracks">${sets.map((s, si) => {
      const raw = Number(arr(s.data)[i]);
      const v = Number.isFinite(raw) ? raw : 0;
      return `<span class="bar-track"><span class="bar-fill${si ? ' alt' : ''}" style="width:${Math.max(0, (v / max) * 82)}%"></span><span class="bar-val">${esc(v.toLocaleString('de-DE'))}</span></span>`;
    }).join('')}</span>
  </div>`).join('');
  const legend = sets.length > 1
    ? `<div class="legend">${sets.map((s, si) => `<span><i class="${si ? 'alt' : ''}"></i>${esc(s.label)}</span>`).join('')}</div>`
    : '';
  return `<div class="w-card"><h3>${esc(chart.title)}</h3>${chart.subtitle ? `<p class="meta">${esc(chart.subtitle)}</p>` : ''}
    <div class="bars" role="img" aria-label="${esc(chart.title)}">${rows}</div>${legend}</div>`;
}

function renderWeeklyIssue(w) {
  const parts = [`<header class="issue-head">
    <p class="issue-date">Wochenbericht ${esc(w.week_id)}${w.date_range ? `, ${esc(w.date_range)}` : ''}</p>
    <h1 class="issue-title">${esc(w.title)}</h1>
    <p class="issue-meta">${esc(w.subtitle || '')}</p>
    <p class="issue-meta" style="margin-top:8px;color:var(--ink-3);font-size:15px">Etwa ${minutes(w.reading_time_min, 45)} Minuten Lesezeit${w.raw_items_analyzed ? `, aus ${Number(w.raw_items_analyzed).toLocaleString('de-DE')} Meldungen der Woche` : ''}.</p>
  </header>`];
  const toc = [];
  const add = (id, title, html) => {
    if (!html) return;
    toc.push({ id, text: title });
    parts.push(`<section class="weekly-block" id="${id}"><h2 class="section-title">${esc(title)}</h2>${html}</section>`);
  };

  add('w-summary', 'Die Woche im Überblick', arr(w.executive_synthesis).map((p) => `<p>${esc(p)}</p>`).join(''));
  add('w-shifts', 'Die großen Verschiebungen', arr(w.macro_shifts).length ? `<div class="card-list">${w.macro_shifts.map((m) => `<article class="w-card">
      <h3>${esc(m.title)}</h3>${m.category ? `<p class="meta">${esc(m.category)}</p>` : ''}
      <p><strong>${esc(m.thesis)}</strong></p>${paras(m.deep_analysis)}
      ${arr(m.evidence).length ? `<h3>Belege</h3><ul>${m.evidence.map((e) => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}
      ${m.implication ? `<h3>Was das in den nächsten 12 bis 24 Monaten heißt</h3>${paras(m.implication)}` : ''}
    </article>`).join('')}</div>` : '');
  add('w-charts', 'In Zahlen', arr(w.charts).length ? `<div class="card-list">${w.charts.map(barsHtml).join('')}</div>` : '');
  add('w-teardowns', 'Startups erklärt', arr(w.teardowns).length ? `<div class="card-list">${w.teardowns.map((t) => `<article class="w-card">
      <h3>${esc(t.name)}</h3><p class="meta">${esc([t.category, t.tagline].filter(Boolean).join(': '))}</p>
      <dl>
        ${t.problem ? `<div><dt>Das Problem</dt><dd>${esc(t.problem)}</dd></div>` : ''}
        ${t.how_it_works ? `<div><dt>So funktioniert es</dt><dd>${esc(t.how_it_works)}</dd></div>` : ''}
        ${t.business_model_and_moat ? `<div><dt>Geschäftsmodell und Schutz vor Nachahmern</dt><dd>${esc(t.business_model_and_moat)}</dd></div>` : ''}
        ${t.risks_and_critique ? `<div><dt>Risiken</dt><dd>${esc(t.risks_and_critique)}</dd></div>` : ''}
        ${t.founder_lesson ? `<div><dt>Was du lernen kannst</dt><dd>${esc(t.founder_lesson)}</dd></div>` : ''}
      </dl>
      ${t.url ? `<p style="margin:16px 0 0"><a href="${esc(safeUrl(t.url))}" target="_blank" rel="noopener noreferrer">Zur Quelle</a></p>` : ''}
    </article>`).join('')}</div>` : '');
  add('w-gaps', 'USA gegen Europa: wo Lücken sind', arr(w.us_vs_eu_gaps).length ? `<div class="card-list">${w.us_vs_eu_gaps.map((g) => `<article class="w-card"><dl>
      <div><dt>In den USA</dt><dd>${esc(g.trend_us)}</dd></div>
      <div><dt>In Deutschland und Europa</dt><dd>${esc(g.eu_dach_reality)}</dd></div>
      <div><dt>Die Chance aus München</dt><dd>${esc(g.munich_angle)}</dd></div>
      ${g.opportunity_score ? `<div><dt>Einschätzung</dt><dd><span class="score">${esc(g.opportunity_score)} von 10</span></dd></div>` : ''}
    </dl></article>`).join('')}</div>` : '');
  add('w-ideas', 'Ideen zum Gründen', arr(w.startup_ideas).length ? `<div class="card-list">${w.startup_ideas.map((s) => `<article class="w-card">
      <h3>${esc(s.title)}</h3>${s.sector ? `<p class="meta">${esc(s.sector)}</p>` : ''}
      <dl>
        <div><dt>Wer zahlt</dt><dd>${esc(s.target_customer)}</dd></div>
        <div><dt>Was heute wehtut</dt><dd>${esc(s.pain_point)}</dd></div>
        <div><dt>Warum jetzt</dt><dd>${esc(s.why_now)}</dd></div>
        <div><dt>Test am Wochenende</dt><dd>${esc(s.mvp_48h)}</dd></div>
        <div><dt>Was es langfristig schützt</dt><dd>${esc(s.moat_potential)}</dd></div>
      </dl>
      ${s.deep_dive_prompt ? `<div class="actions" style="margin-top:16px"><button class="btn" data-act="copy-text" data-text="${esc(s.deep_dive_prompt)}">${ICON.copy}<span>Prompt kopieren</span></button></div>` : ''}
    </article>`).join('')}</div>` : '');
  add('w-reads', 'Lesenswert', arr(w.deep_reads).length ? `<ul class="radar">${w.deep_reads.map((r) => `<li>
      <a href="${esc(safeUrl(r.url))}" target="_blank" rel="noopener noreferrer">${esc(r.title)}</a>
      <span class="radar-via">${esc([r.source, r.est_min ? `${r.est_min} Min.` : ''].filter(Boolean).join(', '))}</span>
      <p>${esc(r.why_read)}</p></li>`).join('')}</ul>` : '');
  return { html: parts.join(''), toc };
}

function weeklyEmptyHtml() {
  return `<div class="empty">
    <p class="issue-date">Wochenbericht</p>
    <h1 class="issue-title">Der erste Wochenbericht erscheint am Sonntag</h1>
    <p>Jeden Tag sammelt Founder Pulse alle Rohmeldungen. Am Sonntag wertet der Agent die ganze Woche aus: die großen Verschiebungen, drei bis vier Startups von Grund auf erklärt, wo Europa den USA hinterherläuft, und Ideen, die man aus München heraus angehen könnte.</p>
    <p>Manuell starten kannst du ihn in Antigravity mit:</p>
    <ol><li><code>python collector/daily.py weekly-prepare</code></li><li>Prompt aus <code>prompts/weekly_deep_dive.md</code> ausführen</li><li><code>python collector/daily.py weekly-publish</code></li></ol>
  </div>`;
}

/* ------------------------------------------------------------ vault */
function renderVault() {
  const saved = $('#savedList');
  saved.innerHTML = state.bookmarks.length
    ? state.bookmarks.map((b, i) => `<article class="vault-item">
        <p class="vault-item-meta">${b.date ? esc(shortDate(b.date)) : ''}</p>
        <h3><a href="${esc(b.date ? `#/heute/${b.date}` : safeUrl(b.url || b.source_url))}">${esc(b.headline)}</a></h3>
        ${b.summary || b.why_it_matters ? `<p>${esc(b.summary || b.why_it_matters)}</p>` : ''}
        <div class="actions">
          ${b.url || b.source_url ? `<a class="btn" href="${esc(safeUrl(b.url || b.source_url))}" target="_blank" rel="noopener noreferrer">Originalquelle</a>` : ''}
          ${b.deep_dive_prompt || b.prompt ? `<button class="btn" data-act="vault-prompt" data-idx="${i}">${ICON.copy}<span>Prompt kopieren</span></button>` : ''}
          <button class="btn" data-act="vault-del" data-idx="${i}">Entfernen</button>
        </div>
      </article>`).join('')
    : '<p class="vault-empty">Noch nichts gemerkt. Unter jeder Story gibt es einen Merken-Knopf.</p>';

  const ideas = $('#ideasList');
  ideas.innerHTML = state.ideas.length
    ? state.ideas.map((idea, i) => `<article class="vault-item">
        <p class="vault-item-meta">${esc(idea.created || '')}</p>
        <h3>${esc(idea.title)}</h3>
        ${idea.notes ? `<p>${esc(idea.notes)}</p>` : ''}
        <div class="actions"><button class="btn" data-act="idea-del" data-idx="${i}">Entfernen</button></div>
      </article>`).join('')
    : '<p class="vault-empty">Noch keine eigenen Ideen notiert.</p>';

  const count = state.bookmarks.length;
  $$('[data-vault-count]').forEach((el) => { el.textContent = count; el.hidden = !count; });
}

function vaultMarkdown() {
  const lines = ['# Founder Pulse: Gemerktes', ''];
  if (state.bookmarks.length) {
    lines.push('## Stories', '');
    state.bookmarks.forEach((b) => {
      lines.push(`- **${b.headline}** (${b.date || ''})`);
      if (b.summary || b.why_it_matters) lines.push(`  ${b.summary || b.why_it_matters}`);
      if (b.url || b.source_url) lines.push(`  Quelle: ${b.url || b.source_url}`);
    });
    lines.push('');
  }
  if (state.ideas.length) {
    lines.push('## Eigene Ideen', '');
    state.ideas.forEach((i) => lines.push(`- **${i.title}**${i.notes ? `: ${i.notes}` : ''}`));
  }
  return lines.join('\n');
}

function toggleBookmark(uid, btn) {
  const idx = state.bookmarks.findIndex((b) => b.uid === uid);
  if (idx >= 0) {
    state.bookmarks.splice(idx, 1);
    toast('Aus „Gemerkt“ entfernt');
  } else {
    const s = storyIndex.get(uid) || {};
    state.bookmarks.unshift({ uid, date: s.date, headline: s.headline, summary: s.summary, url: s.url, deep_dive_prompt: s.prompt });
    toast('Gemerkt');
  }
  saveJSON(KEYS.bookmarks, state.bookmarks);
  const savedNow = idx < 0;
  $$(`[data-act="save"][data-uid="${CSS.escape(uid)}"]`).forEach((b) => {
    b.setAttribute('aria-pressed', String(savedNow));
    b.querySelector('span').textContent = savedNow ? 'Gemerkt' : 'Merken';
  });
  renderVault();
}

/* ------------------------------------------------------------ issue picker + date nav */
function pickerEntries() {
  if (state.view === 'weekly') {
    return (state.manifest?.weekly || []).map((w) => ({ key: w.week_id, href: `#/woche/${w.week_id}`, label: w.week_id, sub: w.title }));
  }
  return (state.manifest?.daily || []).map((d) => ({ key: d.date, href: `#/heute/${d.date}`, label: longDate(d.date), sub: d.headline || d.mood_tag || '' }));
}

function currentKey() {
  return state.view === 'weekly' ? state.weekly?.week_id : state.daily?.date;
}

function updateDateNav() {
  const nav = $('#dateNav');
  const entries = pickerEntries();
  const key = currentKey();
  if (state.view === 'vault' || !entries.length || !key) {
    nav.hidden = true;
    return;
  }
  nav.hidden = false;
  const idx = entries.findIndex((e) => e.key === key);
  $('#issueLabel').textContent = state.view === 'weekly' ? key : shortDate(key);
  $('#prevIssue').disabled = idx < 0 || idx >= entries.length - 1;
  $('#nextIssue').disabled = idx <= 0;
  $('#prevIssue').onclick = () => { if (entries[idx + 1]) location.hash = entries[idx + 1].href; };
  $('#nextIssue').onclick = () => { if (entries[idx - 1]) location.hash = entries[idx - 1].href; };
}

function openPicker(open) {
  const picker = $('#issuePicker');
  const btn = $('#issuePickerBtn');
  if (open) {
    const key = currentKey();
    const entries = pickerEntries();
    picker.innerHTML = entries.length
      ? entries.map((e) => `<a role="menuitem" href="${esc(e.href)}" aria-current="${e.key === key}"><span class="picker-date">${esc(e.label)}</span>${e.sub ? `<span class="picker-head">${esc(e.sub)}</span>` : ''}</a>`).join('')
      : '<p class="picker-empty">Noch keine Ausgaben.</p>';
  }
  picker.hidden = !open;
  btn.setAttribute('aria-expanded', String(open));
}

/* ------------------------------------------------------------ routing */
function parseRoute() {
  const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  const map = { heute: 'daily', woche: 'weekly', gemerkt: 'vault' };
  return { view: map[parts[0]] || 'daily', key: parts[1] || null };
}

function showView(view) {
  state.view = view;
  ['daily', 'weekly', 'vault'].forEach((v) => { $(`#${v}View`).hidden = v !== view; });
  $$('[data-view]').forEach((a) => {
    if (a.dataset.view === view) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
}

function mountIssue(container, tocEl, rendered) {
  storyIndex = storyIndex || new Map();
  container.innerHTML = rendered.html;
  tocEl.innerHTML = tocHtml(rendered.toc);
  container.classList.remove('is-entering');
  void container.offsetWidth;
  container.classList.add('is-entering');
}

async function route() {
  const { view, key } = parseRoute();
  showView(view);
  openPicker(false);
  disconnectObservers();

  try {
    if (view === 'daily') {
      const list = state.manifest.daily || [];
      if (!list.length) {
        setStatus('Noch keine Ausgabe vorhanden. Der erste Daily-Lauf füllt diese Seite.');
        $('#dailyView').hidden = true;
        updateDateNav();
        return;
      }
      const entry = list.find((e) => e.date === key) || list[0];
      if (key && entry.date !== key) history.replaceState(null, '', `#/heute/${entry.date}`);
      if (state.daily?.date !== entry.date) {
        stopActiveAudio();
        setStatus('Ausgabe wird geladen …');
        state.daily = await fetchJSON(entry.path);
        storyIndex = new Map();
        const rendered = state.daily.schema === 2 ? renderIssueV2(state.daily) : renderIssueV1(state.daily);
        mountIssue($('#dailyIssue'), $('#dailyToc'), rendered);
        initPodcastPlayer($('#dailyIssue'), state.daily);
        window.scrollTo(0, 0);
      }
      setStatus('');
      document.title = `Founder Pulse, ${shortDate(state.daily.date)}`;
      observe($('#dailyIssue'), $('#dailyToc'));
      updateProgress();
    } else if (view === 'weekly') {
      const list = state.manifest.weekly || [];
      setStatus('');
      $('#weeklyView .layout').classList.toggle('no-toc', !list.length);
      if (!list.length) {
        state.weekly = null;
        $('#weeklyIssue').innerHTML = weeklyEmptyHtml();
        $('#weeklyToc').innerHTML = '';
        $('#weeklyView .toc').hidden = true;
      } else {
        $('#weeklyView .toc').hidden = false;
        const entry = list.find((e) => e.week_id === key) || list[0];
        if (state.weekly?.week_id !== entry.week_id) {
          state.weekly = await fetchJSON(entry.path);
          mountIssue($('#weeklyIssue'), $('#weeklyToc'), renderWeeklyIssue(state.weekly));
          window.scrollTo(0, 0);
        }
        observe($('#weeklyIssue'), $('#weeklyToc'));
      }
      document.title = 'Founder Pulse, Woche';
    } else {
      setStatus('');
      renderVault();
      document.title = 'Founder Pulse, Gemerkt';
    }
  } catch (err) {
    console.error(err);
    setStatus(`Die Ausgabe konnte nicht geladen werden (${err.message}). Seite neu laden oder später noch einmal versuchen.`);
  }
  updateDateNav();
}

/* ------------------------------------------------------------ events */
function bindEvents() {
  document.addEventListener('click', (ev) => {
    const jump = ev.target.closest('[data-jump]');
    if (jump) {
      ev.preventDefault();
      jumpTo(jump.dataset.jump);
      return;
    }
    const act = ev.target.closest('[data-act]');
    if (act) {
      const { act: action, uid, idx } = act.dataset;
      if (action === 'save') toggleBookmark(uid, act);
      if (action === 'read') setRead(uid, act.getAttribute('aria-pressed') !== 'true');
      if (action === 'prompt') copyText(storyIndex.get(uid)?.prompt || '', 'Prompt kopiert. In Antigravity oder Claude einfügen.');
      if (action === 'copy-text') copyText(act.dataset.text || '', 'Prompt kopiert');
      if (action === 'top') window.scrollTo({ top: 0, behavior: 'smooth' });
      if (action === 'vault-del') { state.bookmarks.splice(Number(idx), 1); saveJSON(KEYS.bookmarks, state.bookmarks); renderVault(); }
      if (action === 'vault-prompt') { const b = state.bookmarks[Number(idx)]; copyText(b.deep_dive_prompt || b.prompt || '', 'Prompt kopiert'); }
      if (action === 'idea-del') { state.ideas.splice(Number(idx), 1); saveJSON(KEYS.ideas, state.ideas); renderVault(); }
      return;
    }
    if (!ev.target.closest('#dateNav')) openPicker(false);
  });

  $('#issuePickerBtn').addEventListener('click', (ev) => {
    ev.stopPropagation();
    openPicker($('#issuePicker').hidden);
  });

  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') openPicker(false);
    if (ev.target.closest?.('input, textarea, select') || ev.metaKey || ev.ctrlKey || ev.altKey) return;
    if ((ev.key === 'j' || ev.key === 'k') && state.view === 'daily') {
      const stories = $$('#dailyIssue .story');
      // A story we jumped to sits exactly `offset` px below the viewport top (html scroll-padding-top).
      const offset = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 84;
      const line = window.scrollY + offset;
      const tops = stories.map((s) => s.getBoundingClientRect().top + window.scrollY);
      const next = ev.key === 'j'
        ? stories.find((_, i) => tops[i] > line + 8)
        : [...stories].reverse().find((_, i) => tops[stories.length - 1 - i] < line - 8);
      if (next) {
        const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        next.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
      }
    }
  });

  $('#ideaForm').addEventListener('submit', (ev) => {
    ev.preventDefault();
    const title = $('#ideaTitle').value.trim();
    if (!title) return;
    state.ideas.unshift({ title, notes: $('#ideaNotes').value.trim(), created: new Date().toLocaleDateString('de-DE') });
    saveJSON(KEYS.ideas, state.ideas);
    ev.target.reset();
    renderVault();
    toast('Idee gespeichert');
  });

  $('#exportVault').addEventListener('click', () => copyText(vaultMarkdown(), 'Als Markdown kopiert'));
  window.addEventListener('hashchange', route);
}

/* ------------------------------------------------------------ init */
async function init() {
  initTheme();
  bindEvents();
  syncTocMode();
  wideToc.addEventListener('change', syncTocMode);
  renderVault();
  try {
    state.manifest = await fetchJSON('data/index.json');
  } catch (err) {
    console.error(err);
    setStatus('Das Ausgabenverzeichnis konnte nicht geladen werden. Bitte Seite neu laden.');
    return;
  }
  if (!location.hash) history.replaceState(null, '', '#/heute');
  route();
}

document.addEventListener('DOMContentLoaded', init);
