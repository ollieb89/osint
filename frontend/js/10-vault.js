    // 7. BEWIJSKLUIS (BERKELEY PROTOCOL + SHA-256)
    // =========================================================================
    function updateAdmiraltyPreview() {
      const s = document.getElementById('ev-source-rel').value;
      const i = document.getElementById('ev-info-cred').value;
      const badge = document.getElementById('admiralty-preview-badge');
      badge.textContent = `[${s}${i}]`;
    }

    async function saveEvidenceItem(e) {
      e.preventDefault();
      const title = document.getElementById('ev-title').value.trim();
      const type = document.getElementById('ev-type').value;
      const url = document.getElementById('ev-url').value.trim();
      const desc = document.getElementById('ev-desc').value.trim();
      const admiralty = document.getElementById('ev-source-rel').value + document.getElementById('ev-info-cred').value;

      try {
        const res = await fetchWithTimeout('/api/vault', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title, item_type: type, url: url || null, admiralty, description: desc })
        }, 6000);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        document.getElementById('vault-form').reset();
        updateAdmiraltyPreview();
        await loadVaultFromServer();
        showToast('Bewijsstuk opgeslagen in PostgreSQL met SHA-256 hash.', 'success');
      } catch (err) {
        const timestamp = new Date().toISOString();
        const hash = await computeSha256(`${title}|${url}|${timestamp}|${desc}`);
        appState.vault.unshift({ id: 'ev-' + Date.now(), title, type, url, timestamp, admiralty, desc, hash });
        saveState();
        document.getElementById('vault-form').reset();
        updateAdmiraltyPreview();
        renderVault();
        showToast('Bewijsstuk lokaal opgeslagen (server niet bereikbaar).', 'warn');
      }
    }

    async function deleteEvidence(id) {
      if (typeof id === 'number' || /^\d+$/.test(String(id))) {
        try {
          const res = await fetchWithTimeout(`/api/vault/${encodeURIComponent(id)}`, { method: 'DELETE' }, 6000);
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          await loadVaultFromServer();
          showToast('Bewijsstuk verwijderd uit PostgreSQL.', 'info');
          return;
        } catch (err) {}
      }
      appState.vault = appState.vault.filter(v => String(v.id) !== String(id));
      saveState();
      renderVault();
      showToast('Bewijsstuk verwijderd.', 'info');
    }

    function renderVault() {
      const filter = document.getElementById('vault-filter')?.value || 'ALL';
      const list = document.getElementById('vault-list');
      document.getElementById('nav-vault-badge').textContent = appState.vault.length;

      const items = appState.vault.filter(v =>
        filter === 'ALL' || (filter === 'Hypothese' ? v.type.startsWith('Hypothese') : v.type === filter)
      );

      list.innerHTML = items.map(v => `
        <div class="p-3.5 rounded-xl bg-obsidian border border-borderSubtle space-y-2">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="font-mono text-[11px] font-bold px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">[${escapeHtml(v.admiralty)}]</span>
              <span class="text-[10px] font-semibold px-2 py-0.5 rounded ${v.type.startsWith('Hypothese') ? 'bg-amber-500/15 text-amber-300' : 'bg-emerald-500/15 text-emerald-300'}">${escapeHtml(v.type)}</span>
            </div>
            <div class="flex items-center gap-2">
              <span class="font-mono text-[10px] text-slate-500">${escapeHtml(v.timestamp)}</span>
              <button data-id="${escapeHtml(v.id)}" onclick="deleteEvidence(this.dataset.id)" class="text-slate-600 hover:text-rose-400 text-xs" title="Verwijder">&times;</button>
            </div>
          </div>
          <div class="text-xs font-bold text-white">${escapeHtml(v.title)}</div>
          <p class="text-[11px] text-slate-300 leading-relaxed">${escapeHtml(v.desc)}</p>
          ${typeof v.url === 'string' && /^https?:\/\//i.test(v.url) ? `<div class="text-[11px] font-mono truncate"><a href="${escapeHtml(v.url)}" target="_blank" rel="noopener noreferrer" class="text-cyan-400 hover:underline">${escapeHtml(v.url)} ↗</a></div>` : ''}
          <div class="pt-1.5 border-t border-borderSubtle/60 flex items-center justify-between gap-2">
            <span class="font-mono text-[10px] text-slate-500 truncate">SHA-256: ${escapeHtml(v.hash)}</span>
            <button data-hash="${escapeHtml(v.hash)}" onclick="copyTextToClipboard(this.dataset.hash, 'SHA-256 hash gekopieerd')" class="shrink-0 text-[10px] font-mono text-cyan-400 hover:text-cyan-300">Kopieer Hash</button>
          </div>
        </div>
      `).join('');
    }

    function exportVaultJson() {
      const blob = new Blob([JSON.stringify(appState.vault, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `bewijskluis_crimedesk_${new Date().toISOString().substring(0, 10)}.json`;
      a.click();
      showToast('Bewijskluis geëxporteerd als JSON.', 'success');
    }

    // =========================================================================
