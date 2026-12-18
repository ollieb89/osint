    // 5. 4-LAAGS DEFENSE-IN-DEPTH LIVE FETCH ENGINE
    // =========================================================================
    function setLayerStatus(layerNum, statusText, statusType, metaText) {
      const badge = document.getElementById(`status-l${layerNum}`);
      const meta = document.getElementById(`meta-l${layerNum}`);
      const styles = {
        loading: 'bg-cyan-500/20 text-cyan-300',
        ok: 'bg-emerald-500/20 text-emerald-300',
        warn: 'bg-amber-500/20 text-amber-300',
        skip: 'bg-slate-800 text-slate-400',
        err: 'bg-rose-500/20 text-rose-300'
      };
      if (badge) {
        badge.className = `text-[10px] font-mono px-1.5 py-0.5 rounded ${styles[statusType] || styles.skip}`;
        badge.textContent = statusText;
      }
      if (meta && metaText) meta.textContent = metaText;
    }

    async function fetchWithTimeout(url, options = {}, timeoutMs = 6500) {
      const controller = new AbortController();
      const id = setTimeout(() => controller.abort(), timeoutMs);
      try {
        const res = await fetch(url, { ...options, signal: controller.signal });
        clearTimeout(id);
        return res;
      } catch (err) {
        clearTimeout(id);
        throw err;
      }
    }

    // Layer 1: Gemini Live OSINT Search (Optional User API Key)
    async function fetchLayer1Gemini() {
      const t0 = performance.now();
      if (!appState.geminiApiKey) {
        setLayerStatus(1, 'OVERGESLAGEN', 'skip', 'Geen API-sleutel (zie Instellingen)');
        logConsole('Laag 1 (Gemini Live): overgeslagen — geen gebruikers-API-sleutel geconfigureerd.', 'INFO');
        return [];
      }
      setLayerStatus(1, 'ZOEKEN...', 'loading', 'Google Search Grounding...');
      try {
        const apiUrl = `https://generativelanguage.googleapis.com/v1beta/models/gemini-3-flash-preview:generateContent?key=${encodeURIComponent(appState.geminiApiKey)}`;
        const payload = {
          contents: [{ parts: [{ text: 'Geef de 3 meest recente nieuwsberichten (met titel, bron en datum) over Jos Leijdekkers, Tema Port cocaïne Ghana, Sierra Leone president Bio of Duazon Liberia. Antwoord kort en feitelijk.' }] }],
          tools: [{ google_search: {} }]
        };
        const res = await fetchWithTimeout(apiUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        }, 10000);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const text = data?.candidates?.[0]?.content?.parts?.[0]?.text || '';
        const ms = Math.round(performance.now() - t0);
        setLayerStatus(1, 'LIVE OK', 'ok', `Latency: ${ms} ms`);
        logConsole(`Laag 1 (Gemini Live Search) geslaagd in ${ms} ms.`, 'OK');
        return [{
          title: 'Gemini Live Grounding Samenvatting',
          source: 'Gemini 3 Flash + Google Search',
          url: '',
          date: new Date().toISOString().substring(0, 16).replace('T', ' ') + ' UTC',
          snippet: text.substring(0, 420),
          layer: 'LAAG 1'
        }];
      } catch (err) {
        const ms = Math.round(performance.now() - t0);
        setLayerStatus(1, 'FOUT', 'err', `Fout (${ms} ms)`);
        logConsole(`Laag 1 (Gemini Live) mislukt: ${err.message}`, 'WARN');
        return [];
      }
    }

    // Layer 2: GDELT 2.0 Multi-Transport (Direct -> AllOrigins Proxy)
    async function fetchLayer2Gdelt() {
      const t0 = performance.now();
      setLayerStatus(2, 'LADEN...', 'loading', 'Direct JSON...');
      const query = encodeURIComponent('("Jos Leijdekkers" OR "Tema Port" cocaine OR "Sierra Leone" Bio OR "Duazon" Liberia)');
      const gdeltUrl = `https://api.gdeltproject.org/api/v2/doc/doc?query=${query}&mode=artlist&maxrecords=6&format=json`;

      const transports = [
        { name: 'Direct JSON', url: gdeltUrl },
        { name: 'AllOrigins Proxy', url: `https://api.allorigins.win/raw?url=${encodeURIComponent(gdeltUrl)}` }
      ];

      for (const tr of transports) {
        try {
          const res = await fetchWithTimeout(tr.url, {}, 5500);
          if (!res.ok) continue;
          const text = await res.text();
          if (!text.trim().startsWith('{')) continue; // Catch GDELT plain-text rate-limit
          const json = JSON.parse(text);
          const articles = (json.articles || []).slice(0, 5).map(a => ({
            title: a.title || 'Geen titel',
            source: a.domain || 'GDELT 2.0',
            url: a.url || '',
            date: a.seendate || 'Recent',
            snippet: `Taal: ${a.language || 'Onbekend'} • Bronland: ${a.sourcecountry || 'Onbekend'}`,
            layer: 'LAAG 2'
          }));
          const ms = Math.round(performance.now() - t0);
          setLayerStatus(2, 'LIVE OK', 'ok', `${tr.name} (${ms} ms)`);
          logConsole(`Laag 2 (GDELT 2.0) geslaagd via ${tr.name}: ${articles.length} berichten (${ms} ms).`, 'OK');
          return articles;
        } catch (e) {
          logConsole(`Laag 2 (${tr.name}) timeout/CORS — probeer volgende transport.`, 'WARN');
        }
      }
      setLayerStatus(2, 'FALLBACK', 'warn', 'CORS/Timeout — zie Laag 3');
      return [];
    }

    // Layer 3: Google News RSS XML-Parser via Proxy
    async function fetchLayer3Rss() {
      const t0 = performance.now();
      setLayerStatus(3, 'LADEN...', 'loading', 'RSS XML Proxy...');
      const rssUrl = 'https://news.google.com/rss/search?q=%22Jos+Leijdekkers%22+OR+%22Tema+Port%22+cocaine+OR+%22Sierra+Leone%22+Bio&hl=en-US&gl=US&ceid=US:en';
      const proxies = [
        { name: 'AllOrigins', url: `https://api.allorigins.win/raw?url=${encodeURIComponent(rssUrl)}` },
        { name: 'CodeTabs', url: `https://api.codetabs.com/v1/proxy?quest=${encodeURIComponent(rssUrl)}` }
      ];

      for (const p of proxies) {
        try {
          const res = await fetchWithTimeout(p.url, {}, 5500);
          if (!res.ok) continue;
          const xmlText = await res.text();
          const doc = new DOMParser().parseFromString(xmlText, 'text/xml');
          const items = Array.from(doc.querySelectorAll('item')).slice(0, 5).map(node => ({
            title: node.querySelector('title')?.textContent || 'Geen titel',
            source: node.querySelector('source')?.textContent || 'Google News RSS',
            url: node.querySelector('link')?.textContent || '',
            date: node.querySelector('pubDate')?.textContent?.substring(0, 22) || 'Recent',
            snippet: 'Opgehaald via Google News RSS XML-parser.',
            layer: 'LAAG 3'
          }));
          if (items.length > 0) {
            const ms = Math.round(performance.now() - t0);
            setLayerStatus(3, 'LIVE OK', 'ok', `${p.name} (${ms} ms)`);
            logConsole(`Laag 3 (Google News RSS) geslaagd via ${p.name}: ${items.length} berichten (${ms} ms).`, 'OK');
            return items;
          }
        } catch (e) {
          logConsole(`Laag 3 (${p.name}) niet bereikbaar.`, 'WARN');
        }
      }
      setLayerStatus(3, 'BASELINE', 'warn', 'Cached Baseline actief');
      return [];
    }

    // Layer 4: OpenSky Network API (West Africa Corridor)
    async function fetchLayer4OpenSky() {
      const t0 = performance.now();
      setLayerStatus(4, 'SCANNEN...', 'loading', 'West-Afrika bbox...');
      // Bounding box covering FNA, ROB, OXB, DSS, ACC (lat 4..16, lon -18..1)
      const url = 'https://opensky-network.org/api/states/all?lamin=4.5&lomin=-18.0&lamax=15.5&lomax=1.0';
      try {
        const res = await fetchWithTimeout(url, {}, 6500);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const states = data.states || [];
        const ms = Math.round(performance.now() - t0);
        setLayerStatus(4, 'LIVE OK', 'ok', `${states.length} toestellen (${ms} ms)`);
        logConsole(`Laag 4 (OpenSky Network): ${states.length} actieve toestellen in West-Afrika corridor (${ms} ms).`, 'OK');
        const sample = states.slice(0, 3).map(s => `${(s[1] || s[0] || 'N/A').trim()} (${s[2] || '?'})`).join(', ');
        return [{
          title: `OpenSky Live Corridor Scan: ${states.length} actieve toestellen (FNA/ROB/OXB/DSS/ACC)`,
          source: 'OpenSky Network API',
          url: 'https://globe.adsbexchange.com/?lat=8.616&lon=-13.195&zoom=6',
          date: new Date().toISOString().substring(11, 19) + ' UTC',
          snippet: states.length > 0 ? `Voorbeeld callsigns: ${sample}. Klik voor volledige ADS-B Exchange kaart.` : 'Geen actieve transponders in bbox op dit moment.',
          layer: 'LAAG 4'
        }];
      } catch (err) {
        setLayerStatus(4, 'FALLBACK', 'warn', 'Gebruik adsb.lol / ADS-B links');
        logConsole(`Laag 4 (OpenSky) rate-limited/timeout — fallback naar directe ADS-B links.`, 'WARN');
        return [{
          title: 'OpenSky API tijdelijk beperkt — Directe ADS-B Corridor Links gereed',
          source: 'Laag 4 Fallback',
          url: 'https://globe.adsbexchange.com/?lat=8.616&lon=-13.195&zoom=6',
          date: new Date().toISOString().substring(11, 19) + ' UTC',
          snippet: 'Open Tab 4 (Maritiem & Luchtvaart) voor 1-klik ADS-B Exchange links op FNA, ROB/MLW, OXB, ACC en DXB.',
          layer: 'LAAG 4'
        }];
      }
    }

    function runAutoCorrelator(items) {
      const keywords = ['leijdekkers', 'bolle jos', 'helen h', 'raptor', 'serval', 'agnes bio', 'tema', 'duazon', 'sanctie', 'uitlevering', 'extradition', 'cocaine'];
      const hits = [];
      items.forEach(item => {
        const hay = `${item.title} ${item.snippet}`.toLowerCase();
        const matched = keywords.filter(k => hay.includes(k));
        if (matched.length > 0) {
          item.matchedKeywords = matched;
          hits.push({ title: item.title, matched });
        }
      });
      const banner = document.getElementById('correlator-banner');
      const summary = document.getElementById('correlator-summary');
      if (hits.length > 0) {
        banner.classList.remove('hidden');
        summary.textContent = `${hits.length} bericht(en) bevatten prioriteitstrefwoorden (${[...new Set(hits.flatMap(h => h.matched))].slice(0, 6).join(', ')}). Controleer op ORANJE/ROOD escalatie.`;
      } else {
        banner.classList.add('hidden');
      }
    }

    // v4.5-selfhosted: Laag 0 (CrimeDesk server database)
    async function fetchLayer0Server() {
      try {
        const res = await fetchWithTimeout('/api/events?limit=30', {}, 5000);
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const rows = await res.json();
        const items = rows.filter(r => r.category === 'NEWS' && r.url).map(r => ({
          title: r.title,
          source: 'CrimeDesk DB (' + r.source + ')',
          url: r.url || '',
          date: r.created_at ? String(r.created_at).substring(0, 16).replace('T', ' ') : 'Recent',
          snippet: 'Server-side verzameld (' + r.category + ', ' + r.severity + ').',
          layer: 'LAAG 0'
        }));
        logConsole('Laag 0 (CrimeDesk server): ' + items.length + ' berichten uit database.', 'OK');
        return items;
      } catch (e) {
        logConsole('Laag 0 (CrimeDesk server) niet bereikbaar.', 'WARN');
        return [];
      }
    }

    // Global Progress Tracker & Button Busy State
    let activeHeavyScan = null;
    const pendingGapSaves = {};

    function setButtonBusy(btnOrId, busy, busyLabel) {
      const btn = typeof btnOrId === 'string' ? document.getElementById(btnOrId) : btnOrId;
      if (!btn) return;
      if (busy) {
        if (!btn.dataset.origHtml) btn.dataset.origHtml = btn.innerHTML;
        btn.disabled = true;
        btn.classList.add('opacity-60', 'cursor-wait');
        if (busyLabel) {
          btn.innerHTML = `<span class="inline-flex items-center gap-1.5"><span class="inline-block w-3 h-3 rounded-full border-2 border-current border-t-transparent animate-spin"></span><span>${escapeHtml(busyLabel)}</span></span>`;
        }
      } else {
        btn.disabled = false;
        btn.classList.remove('opacity-60', 'cursor-wait');
        if (btn.dataset.origHtml) {
          btn.innerHTML = btn.dataset.origHtml;
          delete btn.dataset.origHtml;
        }
      }
    }

    const ProgressTracker = {
      _total: 1,
      _done: 0,
      _startedAt: 0,
      _timer: null,
      _hideTimer: null,
      _cancelled: false,

      start(title, totalSteps, detail = '', opts = {}) {
        if (this._hideTimer) {
          clearTimeout(this._hideTimer);
          this._hideTimer = null;
        }
        if (this._timer) {
          clearInterval(this._timer);
          this._timer = null;
        }
        this._total = Math.max(1, Number(totalSteps) || 1);
        this._done = 0;
        this._startedAt = Date.now();
        this._cancelled = false;

        const wrap = document.getElementById('global-progress-wrap');
        const icon = document.getElementById('gp-icon');
        const bar = document.getElementById('gp-bar');
        const cancelBtn = document.getElementById('gp-cancel-btn');
        const closeBtn = document.getElementById('gp-close-btn');
        if (!wrap) return;

        wrap.classList.remove('hidden', 'border-rose-500/40', 'border-emerald-500/40');
        wrap.classList.add('border-cyan-500/30');
        if (icon) {
          icon.className = 'inline-block w-3.5 h-3.5 rounded-full border-2 border-cyan-400 border-t-transparent animate-spin shrink-0';
          icon.textContent = '';
        }
        if (bar) {
          bar.className = 'h-full rounded-full bg-gradient-to-r from-cyan-500 to-emerald-400 transition-all duration-300';
          bar.style.width = '4%';
        }
        document.getElementById('gp-title').textContent = title;
        document.getElementById('gp-step').textContent = `0/${this._total}`;
        document.getElementById('gp-detail').textContent = detail;
        document.getElementById('gp-stats').textContent = opts.stats || '';
        document.getElementById('gp-pct').textContent = '0%';
        document.getElementById('gp-elapsed').textContent = '0s';
        if (cancelBtn) {
          cancelBtn.disabled = false;
          cancelBtn.classList.toggle('hidden', !opts.cancellable);
        }
        if (closeBtn) closeBtn.classList.add('hidden');

        this._timer = setInterval(() => {
          const secs = Math.max(0, Math.floor((Date.now() - this._startedAt) / 1000));
          const el = document.getElementById('gp-elapsed');
          if (el) el.textContent = `${secs}s`;
        }, 1000);
      },

      update(doneSteps, detail = '', statsText = '', totalOverride = null) {
        if (totalOverride !== null && Number(totalOverride) > 0) {
          this._total = Number(totalOverride);
        }
        this._done = Math.max(0, Math.min(this._total, Number(doneSteps) || 0));
        const pct = Math.max(4, Math.min(100, Math.round((this._done / this._total) * 100)));
        const bar = document.getElementById('gp-bar');
        const stepEl = document.getElementById('gp-step');
        const pctEl = document.getElementById('gp-pct');
        const detailEl = document.getElementById('gp-detail');
        const statsEl = document.getElementById('gp-stats');
        if (bar) bar.style.width = `${pct}%`;
        if (stepEl) stepEl.textContent = `${this._done}/${this._total}`;
        if (pctEl) pctEl.textContent = `${Math.round((this._done / this._total) * 100)}%`;
        if (detail && detailEl) detailEl.textContent = detail;
        if (statsEl && statsText !== undefined) statsEl.textContent = statsText;
      },

      requestCancel() {
        this._cancelled = true;
        const cancelBtn = document.getElementById('gp-cancel-btn');
        if (cancelBtn) cancelBtn.disabled = true;
        const detailEl = document.getElementById('gp-detail');
        if (detailEl) detailEl.textContent = 'Stoppen aangevraagd na huidige stap...';
      },

      isCancelled() {
        return this._cancelled;
      },

      finish(summary, isError = false, statsText = '') {
        if (this._timer) {
          clearInterval(this._timer);
          this._timer = null;
        }
        const secs = Math.max(0, Math.floor((Date.now() - this._startedAt) / 1000));
        const wrap = document.getElementById('global-progress-wrap');
        const icon = document.getElementById('gp-icon');
        const bar = document.getElementById('gp-bar');
        const cancelBtn = document.getElementById('gp-cancel-btn');
        const closeBtn = document.getElementById('gp-close-btn');
        if (!wrap) return;

        wrap.classList.remove('border-cyan-500/30', 'border-rose-500/40', 'border-emerald-500/40');
        wrap.classList.add(isError ? 'border-rose-500/40' : 'border-emerald-500/40');
        if (icon) {
          icon.className = isError
            ? 'inline-flex items-center justify-center w-4 h-4 rounded-full bg-rose-500/20 text-rose-300 text-[10px] font-bold shrink-0'
            : 'inline-flex items-center justify-center w-4 h-4 rounded-full bg-emerald-500/20 text-emerald-300 text-[10px] font-bold shrink-0';
          icon.textContent = isError ? '!' : '✓';
        }
        if (bar) {
          bar.className = `h-full rounded-full transition-all duration-300 ${isError ? 'bg-rose-500' : 'bg-emerald-500'}`;
          if (!isError) bar.style.width = '100%';
        }
        if (!isError) {
          document.getElementById('gp-step').textContent = `${this._total}/${this._total}`;
          document.getElementById('gp-pct').textContent = '100%';
        }
        document.getElementById('gp-detail').textContent = summary;
        document.getElementById('gp-elapsed').textContent = `${secs}s`;
        if (statsText) document.getElementById('gp-stats').textContent = statsText;
        if (cancelBtn) cancelBtn.classList.add('hidden');
        if (closeBtn) closeBtn.classList.remove('hidden');

        this._hideTimer = setTimeout(() => this.hide(), isError ? 12000 : 8000);
      },

      hide() {
        if (this._timer) { clearInterval(this._timer); this._timer = null; }
        if (this._hideTimer) { clearTimeout(this._hideTimer); this._hideTimer = null; }
        const wrap = document.getElementById('global-progress-wrap');
        if (wrap) wrap.classList.add('hidden');
      }
    };

    function formatUtcNowShort() {
      return new Date().toISOString().substring(0, 16).replace('T', ' ') + ' UTC';
    }

    async function runFullOsintCheck(opts = {}) {
      const nested = Boolean(opts.nested);
      const baseStep = Number(opts.baseStep || 0);
      const fastSteps = Number(opts.totalSteps || 6);

      if (!nested) {
        if (activeHeavyScan) {
          showToast(`Er loopt al een scan (${activeHeavyScan}). Wacht tot deze klaar is.`, 'warn');
          return false;
        }
        activeHeavyScan = 'Volledige OSINT-Check';
        ProgressTracker.start('Volledige OSINT-Check (Server-First)', fastSteps, 'Start parallelle server-side OSINT jobs...');
      }

      setButtonBusy('btn-run-check', true, 'Scannen...');
      setButtonBusy('btn-overview-scan', true, 'Scannen...');
      logConsole('Start parallelle server-first OSINT-check...', 'INFO');

      let pollId = null;
      let pollStopped = false;
      let pollInFlight = false;
      let serverOk = false;
      try {
        pollId = setInterval(async () => {
          if (pollStopped || pollInFlight) return;
          pollInFlight = true;
          try {
            const pRes = await fetchWithTimeout('/api/run-check/progress', {}, 3000);
            if (!pRes.ok || pollStopped) return;
            const p = await pRes.json();
            if (pollStopped) return;
            if (p.running) {
              const jobLabels = { news: 'Nieuws & Regio', gdelt: 'GDELT 2.0', aviation: 'adsb.lol Radar', drive: 'Google Drive' };
              const label = jobLabels[p.current_job] || p.current_job || 'Server jobs';
              ProgressTracker.update(
                baseStep + Math.min(4, Number(p.step || 0)),
                `Server-check: ${label} (${Number(p.step || 0)}/${Number(p.total_steps || 4)})...`,
                `${(p.jobs_completed || []).length} klaar`
              );
            }
          } catch (e) {}
          finally {
            pollInFlight = false;
          }
        }, 500);

        let serverConflict = false;
        try {
          const srvRes = await fetchWithTimeout('/api/run-check', { method: 'POST' }, 60000);
          if (srvRes.ok) {
            serverOk = true;
            const srvData = await srvRes.json().catch(() => ({}));
            logConsole(`Server-side OSINT-check voltooid (${(srvData.jobs || []).join(', ')}).`, 'OK');
          } else if (srvRes.status === 409) {
            serverOk = true;
            serverConflict = true;
            logConsole('Server-side OSINT-check draait al; live voortgang wordt gevolgd.', 'WARN');
          }
        } catch (e) {
          logConsole('Server-side /api/run-check niet bereikbaar; browser-proxies worden gestart.', 'WARN');
        }

        pollStopped = true;
        if (pollId) { clearInterval(pollId); pollId = null; }

        if (serverConflict) {
          const jobLabels = { news: 'Nieuws & Regio', gdelt: 'GDELT 2.0', aviation: 'adsb.lol Radar', drive: 'Google Drive' };
          for (let w = 0; w < 80; w++) {
            await new Promise(r => setTimeout(r, 500));
            try {
              const pRes = await fetchWithTimeout('/api/run-check/progress', {}, 3000);
              if (!pRes.ok) break;
              const p = await pRes.json();
              if (!p.running) break;
              const label = jobLabels[p.current_job] || p.current_job || 'Server jobs';
              ProgressTracker.update(
                baseStep + Math.min(4, Number(p.step || 0)),
                `Server-check: ${label} (${Number(p.step || 0)}/${Number(p.total_steps || 4)})...`,
                `${(p.jobs_completed || []).length} klaar`
              );
            } catch (e) {
              break;
            }
          }
        }

        let r0 = [], r1 = [], r2 = [], r3 = [], r4 = [];
        if (serverOk) {
          ProgressTracker.update(baseStep + 4, 'Serverdata en eventuele Gemini Grounding ophalen...');
          const p0 = fetchLayer0Server().then(res => {
            ProgressTracker.update(baseStep + 5, `Server DB feed geladen (${res.length} items)...`);
            return res;
          });
          const p1 = appState.geminiApiKey ? fetchLayer1Gemini() : (setLayerStatus(1, 'OVERGESLAGEN', 'skip', 'Geen API-sleutel (zie Instellingen)'), Promise.resolve([]));
          [r0, r1] = await Promise.all([p0, p1]);
        } else {
          ProgressTracker.update(baseStep + 4, 'Offline fallback: browserlagen 0–4 ophalen...', '', baseStep + 9);
          let layerDone = 0;
          const trackLayer = (label, promise) => promise.then(res => {
            layerDone++;
            ProgressTracker.update(baseStep + 4 + layerDone, `Laag ${label} opgehaald (${layerDone}/5)...`, '', baseStep + 9);
            return res;
          });

          [r0, r1, r2, r3, r4] = await Promise.all([
            trackLayer('0 (Server DB)', fetchLayer0Server()),
            trackLayer('1 (Gemini)', fetchLayer1Gemini()),
            trackLayer('2 (GDELT)', fetchLayer2Gdelt()),
            trackLayer('3 (RSS)', fetchLayer3Rss()),
            trackLayer('4 (OpenSky)', fetchLayer4OpenSky())
          ]);
        }

        const browserOk = {
          l1: r1.length > 0,
          l2: r2.length > 0,
          l3: r3.length > 0,
          l4: r4.length > 0 && r4[0]?.source !== 'Laag 4 Fallback'
        };

        const seenUrls = new Set();
        const combined = [...r0, ...r1, ...r2, ...r3, ...r4].filter(i => {
          if (!i.url) return true;
          if (seenUrls.has(i.url)) return false;
          seenUrls.add(i.url);
          return true;
        });
        const badge = document.getElementById('live-feed-badge');
        if (r1.length + r2.length + r3.length > 0) {
          badge.className = 'text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30';
          badge.textContent = `LIVE FEED (${combined.length} ITEMS)`;
          lastLiveItems = combined;
        } else if (r0.length > 0) {
          badge.className = 'text-[10px] font-mono px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30';
          badge.textContent = `SERVER LIVE (${r0.length} ITEMS)`;
          lastLiveItems = r0;
        } else {
          badge.className = 'text-[10px] font-mono px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30';
          badge.textContent = 'CACHED BASELINE';
          lastLiveItems = BASELINE_FEED.map(b => ({ title: b.title, source: b.source, url: '', date: '17 dec 2026', snippet: b.summary, layer: 'BASELINE' }));
        }

        runAutoCorrelator(lastLiveItems);
        renderLiveFeed(lastLiveItems);
        await Promise.all([
          loadStateFromServer({ onlyFallback: true, browserOk }),
          loadLogbookFromServer(),
          loadGapsFromServer(),
          loadDriveStatus()
        ]);

        if (!nested) {
          ProgressTracker.finish(`OSINT-check voltooid: ${lastLiveItems.length} live items geladen.`, false, `${lastLiveItems.length} items`);
          showToast('Server + live OSINT-check voltooid.', 'success');
        }
        return true;
      } catch (err) {
        if (!nested) {
          ProgressTracker.finish(`OSINT-check fout: ${err.message}`, true);
          showToast(`OSINT-check mislukt: ${err.message}`, 'error');
        }
        throw err;
      } finally {
        pollStopped = true;
        if (pollId) clearInterval(pollId);
        setButtonBusy('btn-run-check', false);
        setButtonBusy('btn-overview-scan', false);
        if (!nested) activeHeavyScan = null;
      }
    }

    async function testConnections() {
      if (activeHeavyScan) {
        showToast(`Er loopt al een scan (${activeHeavyScan}). Wacht tot deze klaar is.`, 'warn');
        return;
      }
      activeHeavyScan = 'Netwerk-Diagnostiek';
      document.getElementById('diagnostics-panel').classList.remove('hidden');
      setButtonBusy('btn-test-connections', true, 'Testen...');
      ProgressTracker.start('Netwerk-Diagnostiek & Live Verbindingstest', 9, 'Controleer /api/health...');
      logConsole('Netwerk-diagnostiek gestart...', 'INFO');
      try {
        try {
          const h = await fetchWithTimeout('/api/health', {}, 4000);
          logConsole(h.ok ? 'CrimeDesk server /api/health: online.' : 'CrimeDesk server /api/health: HTTP ' + h.status, h.ok ? 'OK' : 'WARN');
        } catch (e) {
          logConsole('CrimeDesk server /api/health: niet bereikbaar.', 'WARN');
        }
        ProgressTracker.update(1, 'Controleer /api/state (PostgreSQL)...');
        try {
          const st = await fetchWithTimeout('/api/state', {}, 4000);
          logConsole(st.ok ? 'PostgreSQL state /api/state: online.' : 'PostgreSQL state /api/state: HTTP ' + st.status, st.ok ? 'OK' : 'WARN');
        } catch (e) {
          logConsole('PostgreSQL state /api/state: fout.', 'WARN');
        }
        ProgressTracker.update(2, 'Controleer /api/drive/status...');
        try {
          const dr = await fetchWithTimeout('/api/drive/status', {}, 4000);
          logConsole(dr.ok ? 'Google Drive status endpoint: online.' : 'Drive status: HTTP ' + dr.status, dr.ok ? 'OK' : 'WARN');
        } catch (e) {
          logConsole('Google Drive status endpoint: fout.', 'WARN');
        }
        ProgressTracker.update(3, 'Start live server + browserlagen...');
        await runFullOsintCheck({ nested: true, baseStep: 3, totalSteps: 9 });
        ProgressTracker.finish('Netwerk-diagnostiek en alle OSINT-lagen voltooid.', false, `${lastLiveItems.length} items`);
        showToast('Verbindingstest & OSINT-check voltooid.', 'success');
      } catch (err) {
        ProgressTracker.finish(`Verbindingstest mislukt: ${err.message}`, true);
      } finally {
        setButtonBusy('btn-test-connections', false);
        activeHeavyScan = null;
      }
    }

    // =========================================================================
