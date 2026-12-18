    // 6. RENDERING FUNCTIONS
    // =========================================================================
    function renderLiveFeed(items) {
      const container = document.getElementById('live-feed-container');
      if (!items || items.length === 0) {
        items = BASELINE_FEED.map(b => ({ title: b.title, source: b.source, url: '', date: '17 dec 2026', snippet: b.summary, layer: 'BASELINE' }));
      }
      container.innerHTML = items.map(item => `
        <div class="p-3 rounded-lg bg-obsidian border border-borderSubtle hover:border-cyan-500/30 transition space-y-1.5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300">${escapeHtml(item.layer)}</span>
            <span class="text-[10px] font-mono text-slate-500">${escapeHtml(item.date)}</span>
          </div>
          <div class="text-xs font-semibold text-white">
            ${item.url && /^https?:\/\//i.test(item.url) ? `<a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer" class="hover:text-cyan-300 underline decoration-slate-700">${escapeHtml(item.title)} ↗</a>` : escapeHtml(item.title)}
          </div>
          <p class="text-[11px] text-slate-400 leading-relaxed">${escapeHtml(item.snippet)}</p>
          <div class="flex flex-wrap items-center justify-between gap-2 pt-1">
            <span class="text-[10px] text-slate-500 font-mono">Bron: ${escapeHtml(item.source)}</span>
            ${item.matchedKeywords ? `<span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300">TRIGGER: ${escapeHtml(item.matchedKeywords.join(', '))}</span>` : ''}
          </div>
        </div>
      `).join('');
    }

    function renderBaselineFeed() {
      const container = document.getElementById('baseline-feed-container');
      container.innerHTML = BASELINE_FEED.map(b => `
        <div class="p-3 rounded-lg bg-obsidian border border-borderSubtle space-y-1.5">
          <div class="flex items-center justify-between gap-2">
            <span class="text-[10px] font-mono text-cyan-400 uppercase">${escapeHtml(b.pillar)}</span>
            <span class="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">[${escapeHtml(b.admiralty)}]</span>
          </div>
          <div class="text-xs font-semibold text-white">${escapeHtml(b.title)}</div>
          <p class="text-[11px] text-slate-400 leading-relaxed">${escapeHtml(b.summary)}</p>
          <div class="text-[10px] font-mono text-slate-500">${escapeHtml(b.source)}</div>
        </div>
      `).join('');
    }

    function setTemaFilter(filter) {
      currentTemaFilter = filter;
      document.querySelectorAll('.tema-pill').forEach(btn => {
        const active = btn.getAttribute('data-filter') === filter;
        btn.className = active
          ? 'tema-pill px-3 py-1.5 rounded-lg text-xs font-semibold bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
          : 'tema-pill px-3 py-1.5 rounded-lg text-xs font-semibold bg-obsidian text-slate-400 border border-borderSubtle hover:text-white';
      });
      renderTemaMatrix();
    }

    function renderTemaMatrix() {
      const q = (document.getElementById('tema-search')?.value || '').toLowerCase();
      const container = document.getElementById('tema-results-container');
      const filtered = TEMA_CASES.filter(c => currentTemaFilter === 'ALL' || c.group === currentTemaFilter);

      let html = '';
      filtered.forEach(c => {
        const matchingEntities = c.entities.filter(e =>
          !q || `${c.caseTitle} ${c.volume} ${e.name} ${e.role} ${e.court} ${e.details}`.toLowerCase().includes(q)
        );
        if (matchingEntities.length === 0) return;

        html += `
          <div class="bg-surface border border-borderSubtle rounded-xl overflow-hidden">
            <div class="p-3.5 bg-obsidian/70 border-b border-borderSubtle flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 class="text-xs sm:text-sm font-bold text-white">${escapeHtml(c.caseTitle)}</h3>
                <p class="text-[11px] font-mono text-slate-400 mt-0.5">${escapeHtml(c.volume)} • ${escapeHtml(c.destination)}</p>
              </div>
              <span class="font-mono text-[11px] font-bold px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">[${escapeHtml(c.admiralty)}]</span>
            </div>
            <div class="divide-y divide-borderSubtle">
              ${matchingEntities.map(e => `
                <div class="p-3.5 flex flex-wrap items-start justify-between gap-3 hover:bg-surfaceLight/40 transition">
                  <div class="space-y-1 max-w-3xl">
                    <div class="flex flex-wrap items-center gap-2">
                      <span class="text-xs font-bold text-white">${escapeHtml(e.name)}</span>
                      <span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">${escapeHtml(e.court)}</span>
                    </div>
                    <div class="text-[11px] font-medium text-cyan-300">${escapeHtml(e.role)}</div>
                    <p class="text-[11px] text-slate-400 leading-relaxed">${escapeHtml(e.details)}</p>
                  </div>
                  <a href="https://www.google.com/search?q=${encodeURIComponent(e.dork)}" target="_blank" rel="noopener noreferrer" class="shrink-0 px-2.5 py-1.5 rounded-lg bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-[11px] font-mono text-cyan-300 transition">
                    Google Dork ↗
                  </a>
                </div>
              `).join('')}
            </div>
          </div>
        `;
      });

      container.innerHTML = html || '<div class="p-6 text-center text-xs text-slate-500 bg-surface rounded-xl border border-borderSubtle">Geen resultaten gevonden voor deze filter/zoekopdracht.</div>';
    }

    // v4.5-selfhosted: Operational Action Engine (PostgreSQL + Scans + Telegram)
    let maritimeWatchlist = JSON.parse(JSON.stringify(MARITIME_WATCHLIST));

    function normalizeVaultRow(v) {
      return {
        id: v.id,
        title: v.title || '',
        type: v.item_type || v.type || 'Geverifieerd Feit',
        url: v.url || '',
        timestamp: v.created_at || v.timestamp || '',
        admiralty: v.admiralty || 'B2',
        desc: v.description !== undefined ? v.description : (v.desc || ''),
        hash: v.sha256_hash || v.hash || ''
      };
    }

    let lastServerState = null;
    let serverGapsLoaded = false;

    function formatShortUtcTime(isoStr) {
      if (!isoStr) return '';
      try {
        const d = new Date(isoStr);
        if (Number.isNaN(d.getTime())) return String(isoStr).substring(11, 16) + ' UTC';
        const iso = d.toISOString();
        const todayIso = new Date().toISOString().substring(0, 10);
        if (iso.substring(0, 10) === todayIso) {
          return iso.substring(11, 16) + ' UTC';
        }
        return iso.substring(8, 10) + '/' + iso.substring(5, 7) + ' ' + iso.substring(11, 16) + ' UTC';
      } catch (e) {
        return '';
      }
    }

    function formatCetTimestamp(isoStr) {
      if (!isoStr) return '';
      try {
        const d = new Date(isoStr);
        if (Number.isNaN(d.getTime())) return String(isoStr);
        return d.toLocaleString('nl-NL', {
          timeZone: 'Europe/Amsterdam',
          day: '2-digit',
          month: 'short',
          hour: '2-digit',
          minute: '2-digit',
          timeZoneName: 'short'
        });
      } catch (e) {
        return String(isoStr);
      }
    }

    function applyServerLayerStatuses(layers, opts = {}) {
      if (!layers || typeof layers !== 'object') return;
      const onlyFallback = Boolean(opts.onlyFallback);
      const browserOk = opts.browserOk || {};

      // Laag 1: Gemini Live or Server Drive docs index
      if (!browserOk.l1 && layers.drive && (layers.drive.count > 0 || layers.drive.status !== 'IDLE')) {
        const t = formatShortUtcTime(layers.drive.checked_at);
        const stType = layers.drive.status === 'ERROR' ? 'err' : 'ok';
        const stBadge = layers.drive.status === 'ERROR' ? 'SYNC FOUT' : 'SERVER DB';
        setLayerStatus(1, stBadge, stType, `${layers.drive.count || 0} Drive docs${t ? ' (' + t + ')' : ''} • Gemini optioneel`);
      }

      // Laag 2..4: GDELT, Google News RSS, OpenSky
      const mapping = [
        { num: 2, key: 'gdelt', okKey: 'l2' },
        { num: 3, key: 'rss', okKey: 'l3' },
        { num: 4, key: 'aviation', okKey: 'l4' }
      ];
      mapping.forEach(({ num, key, okKey }) => {
        if (onlyFallback && browserOk[okKey]) return;
        const info = layers[key];
        if (!info || (info.status === 'IDLE' && !info.count)) return;
        const t = formatShortUtcTime(info.checked_at);
        const suffix = t ? ` (${t})` : '';
        if (info.status === 'OK' || (info.count > 0 && info.status !== 'ERROR')) {
          setLayerStatus(num, 'SERVER OK', 'ok', `Server: ${info.detail || info.count}${suffix}`);
        } else if (info.status === 'WARN' || info.status === 'ERROR') {
          setLayerStatus(num, info.status === 'ERROR' ? 'FOUT' : 'SERVER WARN', info.status === 'ERROR' ? 'err' : 'warn', `${info.detail || 'Beperkt'}${suffix}`);
        }
      });
    }

    function applyServerStateToUi(st, opts = {}) {
      if (!st || typeof st !== 'object') return;
      const stoplichtBadge = document.getElementById('kpi-stoplicht-badge');
      const lastCheckBadge = document.getElementById('kpi-last-check-badge');
      const lastCheckEl = document.getElementById('kpi-last-check');
      const lastCheckSub = document.getElementById('kpi-last-check-sub');
      const vesselsCountEl = document.getElementById('kpi-vessels-count');
      const watchlistSubEl = document.getElementById('kpi-watchlist-sub');

      if (st.last_check) {
        const lc = st.last_check;
        const trig = String(lc.trigger_type || 'CHECK').toUpperCase();
        if (stoplichtBadge && lc.id) stoplichtBadge.textContent = `CHECK #${lc.id}`;
        if (lastCheckBadge) {
          lastCheckBadge.className = 'text-[10px] font-mono px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30';
          lastCheckBadge.textContent = `${trig} #${lc.id || '—'}`;
        }
        if (lastCheckEl) lastCheckEl.textContent = formatCetTimestamp(lc.ran_at) || formatShortUtcTime(lc.ran_at);
        if (lastCheckSub) {
          const utcTime = formatShortUtcTime(lc.ran_at);
          lastCheckSub.textContent = `${utcTime ? utcTime + ' • ' : ''}${lc.summary || 'Geverifieerd'}`;
        }
      } else if (st.gaps_summary?.last_scanned_at) {
        if (lastCheckBadge) {
          lastCheckBadge.className = 'text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30';
          lastCheckBadge.textContent = 'GAT-SCAN';
        }
        if (lastCheckEl) lastCheckEl.textContent = formatCetTimestamp(st.gaps_summary.last_scanned_at);
        if (lastCheckSub) lastCheckSub.textContent = `${st.gaps_summary.scanned}/${st.gaps_summary.total} gaten gescand`;
      } else {
        if (lastCheckBadge) {
          lastCheckBadge.className = 'text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300';
          lastCheckBadge.textContent = 'GEREED';
        }
        if (lastCheckEl) lastCheckEl.textContent = 'Nog geen server-check';
        if (lastCheckSub) lastCheckSub.textContent = 'Klik "Draai OSINT-Check" om te starten.';
      }

      if (vesselsCountEl && typeof st.vessels_count === 'number') {
        vesselsCountEl.textContent = `${st.vessels_count} Schepen`;
      }
      if (watchlistSubEl && st.gaps_summary) {
        const gs = st.gaps_summary;
        watchlistSubEl.textContent = `${gs.scanned}/${gs.total} gaten gescand • ${gs.total_findings} treffers (${gs.new_findings} nieuw)`;
      }

      if (st.layers && opts.applyLayers !== false) {
        applyServerLayerStatuses(st.layers, opts);
      }
    }

    async function loadStateFromServer(opts = {}) {
      try {
        const res = await fetchWithTimeout('/api/state', {}, 5000);
        if (!res.ok) return;
        const st = await res.json();
        lastServerState = st;
        if (st.stoplicht) {
          appState.stoplicht = st.stoplicht;
          saveState();
          renderStoplicht();
        }
        applyServerStateToUi(st, opts);
      } catch (e) {
        const badge = document.getElementById('kpi-last-check-badge');
        if (badge && badge.textContent === 'LADEN...') badge.textContent = 'LOKAAL';
      }
    }

    async function loadInitialLiveFeed() {
      try {
        const items = await fetchLayer0Server();
        if (items.length > 0) {
          lastLiveItems = items;
          const badge = document.getElementById('live-feed-badge');
          if (badge) {
            badge.className = 'text-[10px] font-mono px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30';
            badge.textContent = `SERVER LIVE (${items.length} ITEMS)`;
          }
          runAutoCorrelator(items);
          renderLiveFeed(items);
        }
      } catch (e) {}
    }

    let pendingGapsRerender = false;

    async function loadGapsFromServer(opts = {}) {
      try {
        const res = await fetchWithTimeout('/api/gaps', {}, 6000);
        if (!res.ok) return;
        const data = await res.json();
        if (Array.isArray(data.gaps) && data.gaps.length > 0) {
          appState.gaps = data.gaps;
          serverGapsLoaded = true;
          saveState();
          const container = document.getElementById('gaps-list-container');
          const activeEl = document.activeElement;
          const isEditingGap = Boolean(
            container && activeEl && container.contains(activeEl) &&
            (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA' || activeEl.tagName === 'SELECT')
          );
          if (opts.skipContainerIfFocused && isEditingGap) {
            pendingGapsRerender = true;
            renderGapsProgress();
          } else {
            pendingGapsRerender = false;
            renderGaps();
          }
          renderTemaLiveFindings();
          renderMaritimeLiveFindings();
          renderVaultPendingBanner();
        }
      } catch (e) {}
    }

    async function loadVesselsFromServer() {
      try {
        const res = await fetchWithTimeout('/api/vessels', {}, 5000);
        if (!res.ok) return;
        const rows = await res.json();
        if (Array.isArray(rows)) {
          maritimeWatchlist = rows.map(r => ({
            imo: r.imo,
            mmsi: r.mmsi || '',
            name: r.name,
            flag: r.flag || '',
            status: r.last_known_location || '',
            admiralty: r.risk_level || 'MONITOR'
          }));
          renderMaritimeTable();
        }
      } catch (e) {}
    }

    async function loadVaultFromServer() {
      try {
        const res = await fetchWithTimeout('/api/vault', {}, 5000);
        if (!res.ok) return;
        const data = await res.json();
        if (Array.isArray(data.items)) {
          appState.vault = data.items.map(normalizeVaultRow);
          saveState();
          renderVault();
        }
      } catch (e) {}
    }

    async function loadLogbookFromServer() {
      try {
        const res = await fetchWithTimeout('/api/logbook?limit=40', {}, 5000);
        if (!res.ok) return;
        const data = await res.json();
        if (Array.isArray(data.entries) && data.entries.length > 0) {
          appState.logbook = data.entries.map(e => ({
            id: 'srv-' + e.id,
            title: `${e.trigger_type || 'CHECK'} — ${e.ran_at ? String(e.ran_at).substring(0, 16).replace('T', ' ') + ' UTC' : ''}`,
            status: e.stoplicht_status || 'ORANJE',
            summary: e.summary || ''
          }));
          saveState();
          renderLogbook();
        }
      } catch (e) {}
    }

    async function loadOperationalStateFromServer() {
      await Promise.all([
        loadStateFromServer(),
        loadGapsFromServer(),
        loadVesselsFromServer(),
        loadVaultFromServer(),
        loadLogbookFromServer()
      ]);
    }

    async function updateGapField(id, field, value) {
      const gap = appState.gaps.find(g => g.id === id);
      if (!gap) return;
      if (field === 'scan_queries') {
        const arr = String(value || '').split(/\n|,/).map(x => x.trim()).filter(Boolean).slice(0, 8);
        gap.scan_queries = arr;
      } else {
        gap[field] = value;
      }
      saveState();
      if (field === 'status') {
        renderGaps();
      } else {
        renderGapsProgress();
      }
      const prev = pendingGapSaves[id] || Promise.resolve();
      const savePromise = prev.catch(() => {}).then(async () => {
        try {
          const payload = field === 'scan_queries' ? { scan_queries: gap.scan_queries } : { [field]: value };
          const res = await fetchWithTimeout(`/api/gaps/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
          }, 6000);
          if (res.ok) {
            showToast(`Gat #${id} opgeslagen in PostgreSQL.`, 'success');
          } else {
            showToast(`Gat #${id} opslaan mislukt (HTTP ${res.status}).`, 'error');
          }
        } catch (err) {
          showToast(`Gat #${id} opslaan mislukt: ${err.message}`, 'error');
        }
      });
      pendingGapSaves[id] = savePromise;
      try {
        await savePromise;
      } finally {
        if (pendingGapSaves[id] === savePromise) delete pendingGapSaves[id];
      }
    }
