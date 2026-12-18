function selectGraphNode(key) {
      const node = GRAPH_NODES[key] || GRAPH_NODES.leijdekkers;
      const panel = document.getElementById('graph-inspector');
      panel.innerHTML = `
        <div class="space-y-3">
          <div class="flex items-center justify-between border-b border-borderSubtle pb-2">
            <span class="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-obsidian border border-borderSubtle ${node.color}">${escapeHtml(node.badge)}</span>
            <span class="text-[10px] font-mono text-slate-500">INSPECTOR</span>
          </div>
          <h3 class="text-sm font-bold text-white">${escapeHtml(node.title)}</h3>
          <p class="text-xs text-slate-300 leading-relaxed">${escapeHtml(node.facts)}</p>
        </div>
        <div class="pt-4 mt-4 border-t border-borderSubtle flex flex-wrap gap-2">
          ${node.pivots.map(p => p.action
            ? `<button onclick="${p.action}" class="px-3 py-1.5 rounded-lg bg-cyan-600/20 border border-cyan-500/40 text-cyan-300 text-xs font-semibold">${escapeHtml(p.label)}</button>`
            : `<a href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer" class="px-3 py-1.5 rounded-lg bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-cyan-300 text-xs font-mono transition">${escapeHtml(p.label)} ↗</a>`
          ).join('')}
        </div>
      `;
    }

    function renderMaritimeTable() {
      const tbody = document.getElementById('maritime-table-body');
      tbody.innerHTML = maritimeWatchlist.map(s => `
        <tr class="hover:bg-surfaceLight/30 transition">
          <td class="py-3 px-4 font-bold text-white">${escapeHtml(s.name)}</td>
          <td class="py-3 px-4 font-mono text-cyan-300">IMO ${escapeHtml(s.imo)}<br/><span class="text-slate-500 text-[10px]">MMSI ${escapeHtml(s.mmsi || '—')}</span></td>
          <td class="py-3 px-4 text-slate-300">${escapeHtml(s.flag)}</td>
          <td class="py-3 px-4 text-slate-300 max-w-md">${escapeHtml(s.status)}</td>
          <td class="py-3 px-4"><span class="font-mono text-[11px] font-bold px-1.5 py-0.5 rounded ${s.admiralty === 'F6' ? 'bg-amber-500/15 text-amber-300' : 'bg-emerald-500/15 text-emerald-300'}">[${escapeHtml(s.admiralty)}]</span></td>
          <td class="py-3 px-4 text-right whitespace-nowrap space-x-1">
            <a href="https://www.vesselfinder.com/vessels/details/${encodeURIComponent(s.imo)}" target="_blank" rel="noopener noreferrer" class="px-2 py-1 rounded bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-[11px] font-mono text-cyan-300">VF ↗</a>
            <a href="https://www.marinetraffic.com/en/ais/details/ships/imo:${encodeURIComponent(s.imo)}" target="_blank" rel="noopener noreferrer" class="px-2 py-1 rounded bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-[11px] font-mono text-cyan-300">MT ↗</a>
            <a href="https://www.equasis.org/" target="_blank" rel="noopener noreferrer" class="px-2 py-1 rounded bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-[11px] font-mono text-slate-300">Equasis ↗</a>
            <button data-imo="${escapeHtml(s.imo)}" onclick="deleteVessel(this.dataset.imo)" class="px-1.5 py-1 rounded bg-obsidian border border-borderSubtle hover:text-rose-400 text-[11px] font-mono text-slate-500" title="Verwijder uit watchlist">✕</button>
          </td>
        </tr>
      `).join('');
    }

    async function saveVesselForm(e) {
      e.preventDefault();
      const payload = {
        imo: document.getElementById('vs-imo').value.trim(),
        mmsi: document.getElementById('vs-mmsi').value.trim() || null,
        name: document.getElementById('vs-name').value.trim(),
        flag: document.getElementById('vs-flag').value.trim(),
        last_known_location: document.getElementById('vs-loc').value.trim(),
        risk_level: document.getElementById('vs-risk').value
      };
      try {
        const res = await fetchWithTimeout('/api/vessels', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        }, 6000);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        document.getElementById('vessel-add-form').reset();
        document.getElementById('vessel-add-form').classList.add('hidden');
        showToast(`Schip ${payload.name} opgeslagen in watchlist.`, 'success');
        await loadVesselsFromServer();
      } catch (err) {
        showToast(`Schip opslaan mislukt: ${err.message}`, 'error');
      }
    }

    async function deleteVessel(imo) {
      if (!confirm(`Schip IMO ${imo} uit watchlist verwijderen?`)) return;
      try {
        const res = await fetchWithTimeout(`/api/vessels/${encodeURIComponent(imo)}`, { method: 'DELETE' }, 6000);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        showToast(`Schip IMO ${imo} verwijderd.`, 'info');
        await loadVesselsFromServer();
      } catch (err) {
        showToast(`Verwijderen mislukt: ${err.message}`, 'error');
      }
    }

    // =========================================================================
