async function sendTelegramBriefing() {
      const ownTracker = !activeHeavyScan;
      setButtonBusy('btn-tg-briefing', true, 'Versturen...');
      setButtonBusy('btn-logbook-tg', true, 'Versturen...');
      if (ownTracker) {
        ProgressTracker.start('Telegram Operationele Briefing', 1, 'Briefing samenstellen en verzenden...');
      } else {
        showToast('Telegram briefing versturen...', 'info');
      }
      try {
        const res = await fetchWithTimeout('/api/telegram/briefing', { method: 'POST' }, 15000);
        const body = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
        if (ownTracker) ProgressTracker.finish('Operationele briefing verzonden via Telegram.', false);
        showToast('Operationele briefing verzonden via Telegram.', 'success');
      } catch (err) {
        if (ownTracker) ProgressTracker.finish(`Telegram briefing mislukt: ${err.message}`, true);
        showToast(`Telegram: ${err.message}`, 'error');
      } finally {
        setButtonBusy('btn-tg-briefing', false);
        setButtonBusy('btn-logbook-tg', false);
      }
    }

    const REWARD_ROUTE_WEIGHTS = Object.freeze({ 1: 1000, 5: 700, 6: 650, 2: 600, 8: 450, 9: 400, 3: 350, 4: 300, 7: 250, 10: 200 });

    function getAllGapFindings() {
      return (appState.gaps || []).flatMap(g =>
        (Array.isArray(g.findings) ? g.findings : []).map(f => ({ ...f, gap_id: Number(g.id) }))
      );
    }

    function getRewardPriorityGaps(limit = 3) {
      const priorityWeight = { KRITIEK: 120, HOOG: 80, GEMIDDELD: 40, LAAG: 0 };
      return [...(appState.gaps || [])]
        .filter(g => g.status !== 'Gesloten')
        .sort((a, b) => {
          const score = g => (REWARD_ROUTE_WEIGHTS[Number(g.id)] || 0) + (priorityWeight[g.priority] || 0) + Number(g.new_count || 0) * 25;
          return score(b) - score(a) || Number(a.id) - Number(b.id);
        })
        .slice(0, limit);
    }

    function buildTipRouteBriefing() {
      const gaps = appState.gaps || [];
      const activeCritical = gaps.filter(g => g.priority === 'KRITIEK' && g.status !== 'Gesloten').length;
      const newFindings = getAllGapFindings().filter(f => f.status === 'NIEUW').length;
      const priorities = getRewardPriorityGaps(3);
      const lines = [
        '€2M TIPROUTE — OPERATIONELE BRIEFING',
        `Samengesteld: ${new Date().toISOString().substring(0, 16).replace('T', ' ')} UTC`,
        `Stand: ${activeCritical} kritieke gaten actief • ${newFindings} nieuwe treffers • ${(appState.vault || []).length} bewijsstukken.`,
        '',
        'DOEL',
        'Een concrete, actuele en controleerbare locatie- of reistip buiten Sierra Leone rechtstreeks aan het politieteam geven. Prioriteit is een onderzoeksvolgorde, geen kans op aanhouding of uitbetaling.',
        '',
        'PRIORITEIT NU'
      ];
      priorities.forEach((g, index) => {
        lines.push(`${index + 1}. [Gat #${Number(g.id)} • ${g.priority} • ${g.status}] ${g.title}`);
        if (g.why) lines.push(`   Relevantie: ${g.why}`);
        if (g.notes) lines.push(`   Volgende stap: ${g.notes}`);
      });
      lines.push('', 'DOORGEVEN', 'tips-jos@politie.nl • +31 (0) 6 38 88 44 93', 'Niets publiekelijk delen. De politie beoordeelt de tip, aanhouding en eventuele beloning.');
      return lines.join('\n');
    }

    function copyTipRouteBriefing() {
      copyTextToClipboard(buildTipRouteBriefing(), '€2M-tipbriefing gekopieerd.');
    }

    function focusGap(id) {
      switchTab('tab-gaps');
      requestAnimationFrame(() => {
        const card = document.querySelector(`[data-gap-card="${Number(id)}"]`);
        if (!card) return;
        const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        card.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' });
        card.focus({ preventScroll: true });
      });
    }

    function openRewardTip() {
      openModal('modal-rood');
      updateTipPreview();
    }

    function renderRewardRoute() {
      const list = document.getElementById('reward-priority-list');
      if (!list) return;
      const gaps = appState.gaps || [];
      const findings = getAllGapFindings();
      const activeCritical = gaps.filter(g => g.priority === 'KRITIEK' && g.status !== 'Gesloten').length;
      const newFindings = findings.filter(f => f.status === 'NIEUW').length;
      const priorities = getRewardPriorityGaps(3);
      const latestScan = gaps.map(g => String(g.last_scanned_at || '')).filter(Boolean).sort().pop();

      document.getElementById('reward-critical-count').textContent = String(activeCritical);
      document.getElementById('reward-new-count').textContent = String(newFindings);
      document.getElementById('reward-evidence-count').textContent = String((appState.vault || []).length);
      document.getElementById('reward-route-status').textContent = latestScan
        ? `Laatste gat-scan ${formatShortUtcTime(latestScan)}`
        : (serverGapsLoaded ? 'PostgreSQL gekoppeld • nog geen gat-scan' : 'Lokale baseline • nog geen gat-scan');
      document.getElementById('reward-briefing-summary').textContent = priorities.length
        ? `Nu voorop: ${priorities.map(g => `#${Number(g.id)} ${g.title}`).join(' • ')}. Controleer eerst de nieuwste bron en leg daarna de feitelijke waarneming vast.`
        : 'Alle inlichtingengaten zijn gesloten. Controleer of een nieuw signaal een nieuw onderzoeksgat rechtvaardigt.';

      const prioColors = {
        KRITIEK: 'text-rose-300 border-rose-500/30 bg-rose-500/10',
        HOOG: 'text-amber-300 border-amber-500/30 bg-amber-500/10',
        GEMIDDELD: 'text-cyan-300 border-cyan-500/30 bg-cyan-500/10'
      };
      list.innerHTML = priorities.map((g, index) => `
        <article class="border-t border-borderSubtle pt-3 flex flex-col gap-2">
          <div class="flex items-center justify-between gap-2">
            <span class="font-mono text-[10px] text-slate-500">ROUTE ${String(index + 1).padStart(2, '0')} • GAT #${Number(g.id)}</span>
            <span class="px-1.5 py-0.5 rounded border font-mono text-[9px] ${prioColors[g.priority] || 'text-slate-300 border-borderSubtle'}">${escapeHtml(g.priority)}</span>
          </div>
          <h4 class="text-xs font-bold leading-relaxed text-white">${escapeHtml(g.title)}</h4>
          <p class="text-[11px] leading-relaxed text-slate-400 line-clamp-3">${escapeHtml(g.notes || g.why || 'Open het inlichtingengat voor de volgende stap.')}</p>
          <div class="mt-auto flex items-center gap-2 pt-1">
            <button type="button" onclick="focusGap(${Number(g.id)})" class="min-h-11 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] font-semibold transition cursor-pointer">Open route</button>
            <button type="button" onclick="scanSingleGap(${Number(g.id)})" class="min-h-11 px-3 py-2 rounded-lg text-cyan-300 hover:bg-cyan-500/10 text-[11px] font-semibold transition cursor-pointer">Scan bronnen</button>
          </div>
        </article>`).join('');
    }

    function renderGapsProgress() {
      const closed = appState.gaps.filter(g => g.status === 'Gesloten').length;
      const partialCnt = appState.gaps.filter(g => g.status === 'Gedeeltelijk').length;
      const researchCnt = appState.gaps.filter(g => g.status === 'In Onderzoek').length;
      const openCnt = appState.gaps.filter(g => g.status === 'Open').length;
      const total = appState.gaps.length;
      const pct = total ? Math.round(((closed + partialCnt * 0.5 + researchCnt * 0.25) / total) * 100) : 0;
      const scannedCount = appState.gaps.filter(g => Boolean(g.last_scanned_at)).length;
      const totalFindings = appState.gaps.reduce((acc, g) => acc + (Array.isArray(g.findings) ? g.findings.length : 0), 0);
      const totalNew = appState.gaps.reduce((acc, g) => acc + Number(g.new_count || 0), 0);
      let newestScan = '';
      appState.gaps.forEach(g => {
        if (g.last_scanned_at && String(g.last_scanned_at) > newestScan) newestScan = String(g.last_scanned_at);
      });
      const scanTimeStr = newestScan ? formatShortUtcTime(newestScan) : 'nog nooit';

      document.getElementById('gaps-progress-text').textContent = `${closed}/${total} Gesloten • ${partialCnt ? `${partialCnt} Gedeeltelijk • ` : ''}${researchCnt} In onderzoek • ${openCnt} Open (${pct}%)`;
      document.getElementById('gaps-progress-bar').style.width = `${pct}%`;
      document.getElementById('nav-gaps-badge').textContent = total - closed;
      document.getElementById('kpi-gaps-count').textContent = `${openCnt} Open / ${total - closed} Actief`;
      const scanSummaryEl = document.getElementById('gaps-scan-summary');
      if (scanSummaryEl) {
        scanSummaryEl.textContent = `${scannedCount}/${total} Gescand • ${totalFindings} treffers (${totalNew} NIEUW) • Laatste: ${scanTimeStr}`;
      }
      renderRewardRoute();
    }

    function renderGaps() {
      const container = document.getElementById('gaps-list-container');
      const prioColors = {
        KRITIEK: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
        HOOG: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
        GEMIDDELD: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30'
      };
      const statusSelectColors = {
        'Open': 'border-rose-500/50 text-rose-200',
        'In Onderzoek': 'border-cyan-500/50 text-cyan-200',
        'Gedeeltelijk': 'border-amber-500/50 text-amber-200',
        'Gesloten': 'border-emerald-500/50 text-emerald-200'
      };
      container.innerHTML = appState.gaps.map(g => {
        const queriesStr = Array.isArray(g.scan_queries) ? g.scan_queries.join(', ') : '';
        const findings = Array.isArray(g.findings) ? g.findings : [];
        const newCount = Number(g.new_count || 0);
        const lastScanShort = g.last_scanned_at ? formatShortUtcTime(g.last_scanned_at) : '';
        const lastScan = g.last_scanned_at ? String(g.last_scanned_at).substring(0, 16).replace('T', ' ') + ' UTC' : 'Nog niet gescand';
        const pivots = Array.isArray(g.pivots) ? g.pivots : [];
        return `
        <div data-gap-card="${Number(g.id)}" tabindex="-1" class="bg-surface border border-borderSubtle rounded-xl p-4 space-y-3 flex flex-col justify-between focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400">
          <div class="space-y-2">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-mono text-xs font-bold text-slate-500">#${Number(g.id)}</span>
                <span class="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded border ${prioColors[g.priority] || ''}">${escapeHtml(g.priority)}</span>
                ${lastScanShort
                  ? `<span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">GESCAND ${escapeHtml(lastScanShort)} • ${findings.length} treffers</span>`
                  : `<span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 border border-borderSubtle">NIET GESCAND</span>`}
                ${newCount > 0 ? `<span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">${newCount} NIEUW</span>` : ''}
              </div>
              <div class="flex items-center gap-1.5">
                <button id="btn-scan-gap-${Number(g.id)}" onclick="scanSingleGap(${Number(g.id)})" class="px-2.5 py-1 rounded-lg bg-cyan-600/20 hover:bg-cyan-600/30 border border-cyan-500/40 text-cyan-300 text-[11px] font-semibold transition">
                  Scan dit gat
                </button>
                <select onchange="updateGapField(${Number(g.id)}, 'status', this.value)" class="bg-obsidian border ${statusSelectColors[g.status] || 'border-borderSubtle text-white'} rounded-lg px-2 py-1 text-[11px] font-semibold">
                  ${['Open', 'In Onderzoek', 'Gedeeltelijk', 'Gesloten'].map(s => `<option value="${s}" ${g.status === s ? 'selected' : ''}>${s}</option>`).join('')}
                </select>
              </div>
            </div>
            <h3 class="text-xs font-bold text-white">${escapeHtml(g.title)}</h3>
            <p class="text-[11px] text-slate-400">${escapeHtml(g.why)}</p>
            <textarea onchange="updateGapField(${Number(g.id)}, 'notes', this.value)" rows="2" placeholder="Analistennotities..." class="w-full bg-obsidian border border-borderSubtle rounded-lg px-2.5 py-1.5 text-[11px] text-slate-200 focus:outline-none focus:border-cyan-500">${escapeHtml(g.notes || '')}</textarea>
            <div class="space-y-1">
              <div class="flex items-center justify-between text-[10px] font-mono text-slate-500">
                <span>Zoekqueries (komma-gescheiden)</span>
                <span>Laatste scan: ${escapeHtml(lastScan)}</span>
              </div>
              <input type="text" value="${escapeHtml(queriesStr)}" onchange="updateGapField(${Number(g.id)}, 'scan_queries', this.value)" placeholder="zoekterm 1, zoekterm 2..." class="w-full bg-obsidian border border-borderSubtle rounded px-2 py-1 text-[11px] font-mono text-cyan-200 focus:outline-none focus:border-cyan-500">
            </div>
            ${findings.length > 0 ? `
              <div class="pt-2 border-t border-borderSubtle/70 space-y-1.5">
                <div class="text-[10px] font-mono uppercase tracking-wider text-slate-400">Gevonden treffers (${findings.length})</div>
                <div class="space-y-1.5 max-h-60 overflow-y-auto pr-1">
                  ${findings.slice(0, 8).map(f => renderFindingItemHtml(f)).join('')}
                </div>
              </div>
            ` : ''}
          </div>
          <div class="flex flex-wrap gap-1.5 pt-1">
            ${pivots.map(p => (typeof p.url === 'string' && /^https?:\/\//i.test(p.url)) ? `<a href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer" class="px-2 py-1 rounded bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-[10px] font-mono text-cyan-300 transition">${escapeHtml(p.label)} ↗</a>` : '').join('')}
          </div>
        </div>`;
      }).join('');
      renderGapsProgress();
    }
