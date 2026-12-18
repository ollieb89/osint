function renderFindingItemHtml(f, opts = {}) {
      const srcColors = {
        DRIVE: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
        GDELT: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
        RSS: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
        REGIONAL: 'bg-violet-500/15 text-violet-300 border-violet-500/30'
      };
      const safeUrl = typeof f.url === 'string' && /^https?:\/\//i.test(f.url) ? f.url : '';
      return `
      <div class="p-2 rounded-lg bg-obsidian border border-borderSubtle space-y-1">
        <div class="flex flex-wrap items-center justify-between gap-1">
          <div class="flex items-center gap-1.5">
            ${opts.showGapTag && f.gap_id ? `<span class="text-[9px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">GAT #${Number(f.gap_id)}</span>` : ''}
            <span class="text-[9px] font-mono px-1.5 py-0.5 rounded border ${srcColors[f.source_type] || ''}">${escapeHtml(f.source_type)}</span>
            <span class="text-[9px] font-mono text-slate-400">${escapeHtml(f.severity)} • ${escapeHtml(f.status)}</span>
          </div>
          <div class="flex items-center gap-1">
            ${f.doc_id ? `<button onclick="openDocumentReader(${Number(f.doc_id)})" class="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-cyan-300">Lees doc</button>` : (safeUrl ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer" class="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-cyan-300">Open ↗</a>` : '')}
            ${f.status === 'GEVERIFIEERD'
              ? `<span class="px-1.5 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/30 text-[10px] text-emerald-400">In Kluis ✓</span>`
              : `<button onclick="promoteFinding(${Number(f.id)})" class="px-1.5 py-0.5 rounded bg-emerald-600/20 hover:bg-emerald-600/30 text-[10px] text-emerald-300" title="Zet in Bewijskluis">→ Kluis</button>`}
            <button onclick="sendFindingTelegram(${Number(f.id)})" class="px-1.5 py-0.5 rounded bg-cyan-600/20 hover:bg-cyan-600/30 text-[10px] text-cyan-300" title="Stuur naar Telegram">TG</button>
            <button onclick="ignoreFinding(${Number(f.id)})" class="px-1.5 py-0.5 rounded bg-slate-800 hover:text-rose-400 text-[10px] text-slate-400" title="Negeer">✕</button>
          </div>
        </div>
        <div class="text-[11px] font-semibold text-white">${escapeHtml(f.title)}</div>
        ${f.snippet ? `<div class="text-[10px] text-slate-400 line-clamp-2">${formatHighlightedSnippet(f.snippet)}</div>` : ''}
      </div>`;
    }

    async function scanSingleGap(id) {
      if (activeHeavyScan) {
        showToast(`Er loopt al een scan (${activeHeavyScan}). Wacht tot deze klaar is.`, 'warn');
        return;
      }
      activeHeavyScan = `Gat #${id}`;
      setButtonBusy(`btn-scan-gap-${id}`, true, 'Scannen...');
      ProgressTracker.start(`Inlichtingengat #${id} scannen`, 2, `Drive FTS + GDELT + RSS voor Gat #${id}...`);
      showToast(`Gat #${id} wordt gescand (Drive + GDELT + RSS)...`, 'info');
      try {
        if (pendingGapSaves[id]) await pendingGapSaves[id];
        const res = await fetchWithTimeout(`/api/gaps/${encodeURIComponent(id)}/scan`, { method: 'POST' }, 60000);
        const body = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
        ProgressTracker.update(1, `Treffers verwerkt (${body.drive_hits} Drive, ${body.live_hits} live), vernieuwen...`);
        await Promise.all([loadGapsFromServer(), loadStateFromServer()]);
        const statusNote = body.status_changed ? ` • Status → ${body.status}` : '';
        ProgressTracker.finish(`Gat #${id} gescand: ${body.new_findings} nieuwe treffers${statusNote}.`, false, `${body.drive_hits} Drive • ${body.live_hits} live`);
        showToast(`Gat #${id}: ${body.new_findings} nieuwe treffers (${body.drive_hits} Drive, ${body.live_hits} live)${statusNote}.`, (body.new_findings > 0 || body.status_changed) ? 'success' : 'info');
      } catch (err) {
        ProgressTracker.finish(`Scan gat #${id} mislukt: ${err.message}`, true);
        showToast(`Scan gat #${id} mislukt: ${err.message}`, 'error');
      } finally {
        setButtonBusy(`btn-scan-gap-${id}`, false);
        activeHeavyScan = null;
      }
    }

    async function scanOpenGaps(opts = {}) {
      if (activeHeavyScan) {
        showToast(`Er loopt al een scan (${activeHeavyScan}). Wacht tot deze klaar is.`, 'warn');
        return;
      }
      const priorityFilter = opts && opts.priority ? String(opts.priority).toUpperCase() : '';
      const targetGaps = (appState.gaps || []).filter(g => g.status !== 'Gesloten' && (!priorityFilter || String(g.priority || '').toUpperCase() === priorityFilter));
      const label = priorityFilter === 'KRITIEK' ? 'Kritieke open gaten' : 'Alle open gaten';
      const btnId = priorityFilter === 'KRITIEK' ? 'btn-scan-critical-gaps' : 'btn-scan-all-gaps';
      if (targetGaps.length === 0) {
        showToast(priorityFilter ? `Geen open ${priorityFilter}-gaten om te scannen.` : 'Alle 10 gaten zijn gesloten.', 'info');
        return;
      }
      activeHeavyScan = label;
      setButtonBusy(btnId, true, 'Scannen...');
      ProgressTracker.start(`${label} scannen`, targetGaps.length, `Start scan (${targetGaps.length} gaten)...`, { cancellable: true });

      let totalNew = 0;
      let totalDrive = 0;
      let totalLive = 0;
      let totalAlerts = 0;
      let statusChangedCount = 0;
      let scannedCount = 0;
      let errorCount = 0;
      let lastStepRefreshed = false;

      try {
        for (let i = 0; i < targetGaps.length; i++) {
          if (ProgressTracker.isCancelled()) break;
          lastStepRefreshed = false;
          const g = targetGaps[i];
          ProgressTracker.update(i, `Gat #${g.id}: ${String(g.title || '').slice(0, 60)}...`, `${totalNew} nieuw`);
          setButtonBusy(`btn-scan-gap-${g.id}`, true, 'Bezig...');
          let stepOk = false;
          try {
            if (pendingGapSaves[g.id]) await pendingGapSaves[g.id];
            const res = await fetchWithTimeout(`/api/gaps/${encodeURIComponent(g.id)}/scan`, { method: 'POST' }, 60000);
            const body = await res.json().catch(() => ({}));
            if (res.status === 409) {
              errorCount++;
              showToast(body.detail || 'Server gat-scan is al bezig; batch gestopt.', 'warn');
              break;
            }
            if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
            stepOk = true;
            scannedCount++;
            totalNew += Number(body.new_findings || 0);
            totalDrive += Number(body.drive_hits || 0);
            totalLive += Number(body.live_hits || 0);
            totalAlerts += Number(body.alerts_sent || 0);
            if (body.status_changed) statusChangedCount++;
          } catch (e) {
            errorCount++;
            logConsole(`Scan fout voor Gat #${g.id}: ${e.message}`, 'WARN');
          } finally {
            setButtonBusy(`btn-scan-gap-${g.id}`, false);
          }
          ProgressTracker.update(i + 1, `Gat #${g.id} afgerond (${scannedCount}/${targetGaps.length})`, `${totalNew} nieuw • ${totalDrive} Drive • ${totalLive} live`);
          if (stepOk) {
            await loadGapsFromServer({ skipContainerIfFocused: true });
            lastStepRefreshed = true;
          }
        }
        await Promise.all([
          !lastStepRefreshed ? loadGapsFromServer({ skipContainerIfFocused: true }) : Promise.resolve(),
          loadStateFromServer()
        ]);
        const stoppedNote = ProgressTracker.isCancelled() ? ' (afgebroken door gebruiker)' : '';
        const errNote = errorCount ? ` • ${errorCount} fout(en)` : '';
        const statusNote = statusChangedCount ? ` • ${statusChangedCount} status bijgewerkt` : '';
        ProgressTracker.finish(`Scan klaar${stoppedNote}: ${scannedCount}/${targetGaps.length} gaten, ${totalNew} nieuwe treffers${statusNote}${errNote}.`, errorCount > 0 && scannedCount === 0, `${totalDrive} Drive • ${totalLive} live`);
        showToast(`Scan klaar${stoppedNote}: ${scannedCount} gaten, ${totalNew} nieuwe treffers${statusNote} (${totalAlerts} Telegram-alerts).`, errorCount ? 'warn' : 'success');
      } finally {
        setButtonBusy(btnId, false);
        activeHeavyScan = null;
      }
    }

    function scanAllOpenGaps() {
      return scanOpenGaps();
    }

    function _renderScopedFindingsCard(containerId, heading, subtitle, gapIds, extraBannerHtml = '') {
      const box = document.getElementById(containerId);
      if (!box) return;
      const scopedGaps = (appState.gaps || []).filter(g => gapIds.includes(Number(g.id)));
      const allFindings = [];
      let newestScan = '';
      scopedGaps.forEach(g => {
        if (g.last_scanned_at && String(g.last_scanned_at) > newestScan) newestScan = String(g.last_scanned_at);
        (Array.isArray(g.findings) ? g.findings : []).forEach(f => {
          allFindings.push({ ...f, gap_id: g.id });
        });
      });
      allFindings.sort((a, b) => Number(b.id || 0) - Number(a.id || 0));

      if (allFindings.length === 0 && !extraBannerHtml) {
        box.classList.add('hidden');
        box.innerHTML = '';
        return;
      }

      const newCount = allFindings.filter(f => f.status === 'NIEUW').length;
      const lastScanLabel = newestScan ? newestScan.substring(0, 16).replace('T', ' ') + ' UTC' : 'Nog niet gescand';
      box.classList.remove('hidden');
      box.innerHTML = `
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-borderSubtle pb-2.5">
          <div>
            <h3 class="text-xs sm:text-sm font-bold text-white flex items-center gap-2">
              <span>${escapeHtml(heading)}</span>
              <span class="font-mono text-[10px] px-1.5 py-0.5 rounded ${newCount > 0 ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' : 'bg-slate-800 text-slate-300'}">${newCount} NIEUW / ${allFindings.length} TOTAAL</span>
            </h3>
            <p class="text-[11px] text-slate-400">${escapeHtml(subtitle)} • Laatste scan: ${escapeHtml(lastScanLabel)}</p>
          </div>
          <button onclick="switchTab('tab-gaps')" class="px-2.5 py-1 rounded-lg bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-[11px] font-mono text-cyan-300 transition">Open in Gaten-tracker →</button>
        </div>
        ${extraBannerHtml}
        ${allFindings.length > 0 ? `<div class="grid grid-cols-1 md:grid-cols-2 gap-2.5 max-h-72 overflow-y-auto pr-1">${allFindings.slice(0, 10).map(f => renderFindingItemHtml(f, { showGapTag: true })).join('')}</div>` : '<p class="text-xs text-slate-400">Nog geen live treffers gevonden voor deze selectie.</p>'}
      `;
    }

    function renderTemaLiveFindings() {
      _renderScopedFindingsCard(
        'tema-live-findings-card',
        'Live Tema-Treffers (Gaten #8, #9, #10 — Drive + GDELT + RSS)',
        'Automatisch verzameld rond 2,75t gari #2, Fresna/Gouderak Rod & High Court Accra / Kwabenya',
        [8, 9, 10]
      );
    }

    async function scanTemaDossiers() {
      if (activeHeavyScan) {
        showToast(`Er loopt al een scan (${activeHeavyScan}). Wacht tot deze klaar is.`, 'warn');
        return;
      }
      const temaGapIds = [8, 9, 10];
      activeHeavyScan = 'Tema-dossiers scan';
      setButtonBusy('btn-scan-tema', true, 'Scannen...');
      ProgressTracker.start('Tema Port-Matrix Scan (Gaten #8, #9, #10)', temaGapIds.length, 'Start gerichte Ghana/Tema-scan...', { cancellable: true });

      let totalNew = 0;
      let totalDrive = 0;
      let totalLive = 0;
      let done = 0;
      let errors = 0;

      try {
        for (let i = 0; i < temaGapIds.length; i++) {
          if (ProgressTracker.isCancelled()) break;
          const gid = temaGapIds[i];
          ProgressTracker.update(i, `Scannen Gat #${gid} (Drive FTS + GDELT + RSS)...`, `${totalNew} nieuw`);
          let stepOk = false;
          try {
            if (pendingGapSaves[gid]) await pendingGapSaves[gid];
            const res = await fetchWithTimeout(`/api/gaps/${gid}/scan`, { method: 'POST' }, 60000);
            const body = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
            stepOk = true;
            done++;
            totalNew += Number(body.new_findings || 0);
            totalDrive += Number(body.drive_hits || 0);
            totalLive += Number(body.live_hits || 0);
          } catch (e) {
            errors++;
          }
          ProgressTracker.update(i + 1, `Gat #${gid} klaar`, `${totalNew} nieuw • ${totalDrive} Drive • ${totalLive} live`);
          if (stepOk) await loadGapsFromServer({ skipContainerIfFocused: true });
        }
        await Promise.all([done === 0 ? loadGapsFromServer() : Promise.resolve(), loadStateFromServer()]);
        const stoppedNote = ProgressTracker.isCancelled() ? ' (afgebroken door gebruiker)' : '';
        ProgressTracker.finish(`Tema-scan klaar${stoppedNote}: ${done}/${temaGapIds.length} dossiers, ${totalNew} nieuwe treffers.`, errors > 0 && done === 0, `${totalDrive} Drive • ${totalLive} live`);
        showToast(`Tema-scan klaar${stoppedNote}: ${totalNew} nieuwe treffers (${totalDrive} Drive, ${totalLive} live).`, errors ? 'warn' : 'success');
      } finally {
        setButtonBusy('btn-scan-tema', false);
        activeHeavyScan = null;
      }
    }

    let lastMaritimeOpenSkyMsg = '';

    function renderMaritimeLiveFindings() {
      const banner = lastMaritimeOpenSkyMsg
        ? `<div class="p-2.5 rounded-lg bg-obsidian border border-cyan-500/30 text-[11px] font-mono text-cyan-200">${escapeHtml(lastMaritimeOpenSkyMsg)}</div>`
        : '';
      _renderScopedFindingsCard(
        'maritime-live-findings-card',
        'Live Maritieme & Luchtvaart-Treffers (Gaten #2, #3, #4 + OpenSky)',
        'Corridor West-Afrika, Liberiaanse tail-number sporen, Nisa/Tunaryan schepen & Dubai UBO-bruggen',
        [2, 3, 4],
        banner
      );
    }

    async function scanMaritimeAndAviation() {
      if (activeHeavyScan) {
        showToast(`Er loopt al een scan (${activeHeavyScan}). Wacht tot deze klaar is.`, 'warn');
        return;
      }
      const gapIds = [2, 3, 4];
      const totalSteps = 5;
      activeHeavyScan = 'Maritiem & Luchtvaart scan';
      setButtonBusy('btn-scan-maritime', true, 'Scannen...');
      ProgressTracker.start('Maritiem & Luchtvaart Corridor Scan', totalSteps, 'OpenSky server + browser corridor scan...', { cancellable: true });

      let totalNew = 0;
      let totalDrive = 0;
      let totalLive = 0;
      let errors = 0;

      try {
        try {
          const [, osItems] = await Promise.all([
            fetchWithTimeout('/api/run-check?jobs=aviation', { method: 'POST' }, 25000).catch(() => null),
            fetchLayer4OpenSky()
          ]);
          if (Array.isArray(osItems) && osItems[0]) {
            lastMaritimeOpenSkyMsg = `${osItems[0].title} — ${osItems[0].snippet}`;
          }
        } catch (e) {
          errors++;
        }
        ProgressTracker.update(1, 'OpenSky Luchtvaart-corridor bijgewerkt, start maritieme gaten...');

        for (let i = 0; i < gapIds.length; i++) {
          if (ProgressTracker.isCancelled()) break;
          const gid = gapIds[i];
          ProgressTracker.update(1 + i, `Scannen maritiem/luchtvaart Gat #${gid}...`, `${totalNew} nieuw`);
          let stepOk = false;
          try {
            if (pendingGapSaves[gid]) await pendingGapSaves[gid];
            const res = await fetchWithTimeout(`/api/gaps/${gid}/scan`, { method: 'POST' }, 60000);
            const body = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
            stepOk = true;
            totalNew += Number(body.new_findings || 0);
            totalDrive += Number(body.drive_hits || 0);
            totalLive += Number(body.live_hits || 0);
          } catch (e) {
            errors++;
          }
          ProgressTracker.update(2 + i, `Gat #${gid} klaar`, `${totalNew} nieuw • ${totalDrive} Drive • ${totalLive} live`);
          if (stepOk) await loadGapsFromServer({ skipContainerIfFocused: true });
        }

        await Promise.all([loadVesselsFromServer(), loadStateFromServer()]);
        const stoppedNote = ProgressTracker.isCancelled() ? ' (afgebroken door gebruiker)' : '';
        ProgressTracker.finish(`Maritieme & luchtvaartscan klaar${stoppedNote}: ${totalNew} nieuwe treffers.`, errors > 0 && totalNew === 0, `${totalDrive} Drive • ${totalLive} live`);
        showToast(`Maritieme & luchtvaartscan voltooid${stoppedNote} (${totalNew} nieuwe treffers).`, errors ? 'warn' : 'success');
      } finally {
        setButtonBusy('btn-scan-maritime', false);
        activeHeavyScan = null;
      }
    }

    function renderVaultPendingBanner() {
      const banner = document.getElementById('vault-pending-banner');
      if (!banner) return;
      const newCount = (appState.gaps || []).reduce((acc, g) => acc + Number(g.new_count || 0), 0);
      if (newCount <= 0) {
        banner.classList.add('hidden');
        banner.innerHTML = '';
        return;
      }
      banner.classList.remove('hidden');
      banner.innerHTML = `
        <span class="text-amber-200 font-semibold">${newCount} nieuwe treffer(s) uit inlichtingengaten wachten op beoordeling of opname in de Bewijskluis.</span>
        <button onclick="switchTab('tab-gaps')" class="px-2.5 py-1 rounded bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 text-[11px] font-semibold transition">Bekijk in Tab 3 →</button>
      `;
    }

    async function refreshVaultAndCheckFindings() {
      const ownTracker = !activeHeavyScan;
      setButtonBusy('btn-vault-scan', true, 'Verversen...');
      if (ownTracker) {
        ProgressTracker.start('Bewijskluis & Treffers verversen', 2, 'Ophalen opgeslagen bewijsstukken...');
      }
      try {
        await loadVaultFromServer();
        if (ownTracker) ProgressTracker.update(1, 'Controleren nieuwe inlichtingentreffers...');
        await loadGapsFromServer();
        const newCount = (appState.gaps || []).reduce((acc, g) => acc + Number(g.new_count || 0), 0);
        if (ownTracker) {
          ProgressTracker.finish(`Bewijskluis up-to-date (${appState.vault.length} stukken, ${newCount} nieuwe treffers).`, false, `${appState.vault.length} bewijs`);
        }
        showToast(`Bewijskluis ververst (${appState.vault.length} stukken, ${newCount} nieuwe treffers).`, 'success');
      } catch (err) {
        if (ownTracker) ProgressTracker.finish(`Verversen mislukt: ${err.message}`, true);
        showToast(`Bewijskluis verversen mislukt: ${err.message}`, 'error');
      } finally {
        setButtonBusy('btn-vault-scan', false);
      }
    }

    async function promoteFinding(findingId) {
      try {
        const res = await fetchWithTimeout(`/api/findings/${encodeURIComponent(findingId)}/promote`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ admiralty: 'B2', item_type: 'Geverifieerd Feit' })
        }, 8000);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        showToast('Treffer gepromoveerd naar Bewijskluis (SHA-256).', 'success');
        await Promise.all([loadGapsFromServer(), loadVaultFromServer()]);
      } catch (err) {
        showToast(`Promoveren mislukt: ${err.message}`, 'error');
      }
    }

    async function ignoreFinding(findingId) {
      try {
        const res = await fetchWithTimeout(`/api/findings/${encodeURIComponent(findingId)}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ status: 'GENEGEERD' })
        }, 6000);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        showToast('Treffer genegeerd.', 'info');
        await loadGapsFromServer();
      } catch (err) {
        showToast(`Negeren mislukt: ${err.message}`, 'error');
      }
    }

    async function sendFindingTelegram(findingId) {
      try {
        const res = await fetchWithTimeout(`/api/findings/${encodeURIComponent(findingId)}/telegram`, { method: 'POST' }, 12000);
        const body = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
        showToast('Treffer verzonden naar Telegram.', 'success');
      } catch (err) {
        showToast(`Telegram: ${err.message}`, 'error');
      }
    }
