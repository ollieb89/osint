    // 10. NOTEBOOKLM DOSSIER & BRONNEN (v4.5-selfhosted)
    // =========================================================================
    const DOSSIER_CATEGORY_META = [
      { key: 'ALL', label: 'Alle' },
      { key: 'TIJDLIJN', label: 'Tijdlijn' },
      { key: 'ENTITEIT', label: 'Entiteiten' },
      { key: 'DOSSIER', label: 'Dossiers' },
      { key: 'MARITIEM', label: 'Maritiem' },
      { key: 'GAT', label: 'Inlichtingengaten' },
      { key: 'BEWIJS', label: 'Bewijskluis' },
      { key: 'BRON', label: 'Bronnen' },
      { key: 'NOTITIE', label: 'Notities' }
    ];

    const NOTEBOOK_EXPORT_PROMPT = `Exporteer ALLE bronnen, tijdlijnfeiten, personen/entiteiten, zaken, maritieme/luchtvaartgegevens, openstaande inlichtingengaten, bewijsstukken en losse notities uit dit volledige NotebookLM-notebook naar één geldig JSON-object. Laat geen feiten, data, bedragen, namen of bronverwijzingen weg.

Gebruik exact dit JSON-formaat (alleen JSON, zonder extra tekst):
{
  "items": [
    {
      "category": "TIJDLIJN | ENTITEIT | DOSSIER | MARITIEM | GAT | BEWIJS | BRON | NOTITIE",
      "title": "Korte duidelijke titel",
      "summary": "Kernfeiten in 1-2 zinnen",
      "body": "Volledige details, context, citaten en relaties uit de bronnen",
      "source_name": "Naam van de bron of notitie",
      "source_url": "https://... (of leeg)",
      "event_date": "YYYY-MM-DD (of leeg)",
      "confidence": "A1 / B2 / C3",
      "tags": ["trefwoord1", "trefwoord2"]
    }
  ]
}`;

    let dossierState = { total: 0, counts: {}, items: [], activeCategory: 'ALL' };
    let driveDocsState = { configured: false, folder_configured: false, credentials_present: false, total: 0, counts: {}, documents: [], activeCategory: 'ALL', last_synced_at: null, total_chars: 0 };
    let activeReaderDoc = null;
    let docSearchTimer = null;

    function updateNavDossierBadge() {
      const badge = document.getElementById('nav-dossier-badge');
      if (badge) badge.textContent = String((driveDocsState.total || 0) + (dossierState.total || 0));
    }

    async function loadDriveStatus() {
      try {
        const res = await fetchWithTimeout('/api/drive/status', {}, 6000);
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const s = await res.json();
        driveDocsState.configured = Boolean(s.configured);
        driveDocsState.folder_configured = Boolean(s.folder_configured);
        driveDocsState.credentials_present = Boolean(s.credentials_present);
        driveDocsState.total_chars = Number(s.total_chars || 0);
        driveDocsState.last_synced_at = s.last_synced_at || null;

        const pill = document.getElementById('drive-status-pill');
        const meta = document.getElementById('drive-status-meta');
        if (pill) {
          if (s.configured) {
            pill.className = 'px-2 py-0.5 text-[10px] font-mono rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30';
            pill.textContent = `ACTIEF • ${s.document_count} DOCS`;
          } else {
            pill.className = 'px-2 py-0.5 text-[10px] font-mono rounded bg-amber-500/15 text-amber-300 border border-amber-500/30';
            pill.textContent = 'WACHT OP SERVICE ACCOUNT';
          }
        }
        if (meta) {
          if (s.configured) {
            const when = s.last_synced_at ? new Date(s.last_synced_at).toLocaleString('nl-NL') : 'nog niet gesynct';
            const kb = Math.round((s.total_chars || 0) / 1000);
            meta.textContent = `Laatste sync: ${when} • ${s.document_count} documenten (${kb.toLocaleString('nl-NL')}k tekens doorzoekbaar in PostgreSQL).`;
          } else {
            meta.textContent = `Folder ID: ${s.folder_configured ? 'ingesteld' : 'ontbreekt'} • Service Account JSON (/run/secrets/drive-sa.json): ${s.credentials_present ? 'aanwezig' : 'ontbreekt'}.`;
          }
        }
      } catch (e) {
        logConsole('Google Drive status ophalen mislukt.', 'WARN');
      }
    }

    async function loadDocumentsFromServer() {
      try {
        const q = (document.getElementById('doc-search')?.value || '').trim();
        const params = new URLSearchParams({ limit: '150' });
        if (driveDocsState.activeCategory !== 'ALL') params.set('category', driveDocsState.activeCategory);
        if (q) params.set('q', q);
        const res = await fetchWithTimeout('/api/documents?' + params.toString(), {}, 8000);
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const data = await res.json();
        driveDocsState.total = Number(data.total || 0);
        driveDocsState.counts = data.counts || {};
        driveDocsState.documents = Array.isArray(data.documents) ? data.documents : [];
      } catch (e) {
        logConsole('Documenten ophalen via /api/documents mislukt.', 'WARN');
      }
      updateNavDossierBadge();
      renderDocPills();
      renderDocuments();
    }

    function onDocSearchInput() {
      if (docSearchTimer) clearTimeout(docSearchTimer);
      docSearchTimer = setTimeout(() => { loadDocumentsFromServer(); }, 250);
    }

    function setDocCategory(cat) {
      driveDocsState.activeCategory = cat;
      renderDocPills();
      loadDocumentsFromServer();
    }

    async function syncGoogleDrive(force = false) {
      if (activeHeavyScan) {
        showToast(`Er loopt al een scan (${activeHeavyScan}). Wacht tot deze klaar is.`, 'warn');
        return;
      }
      const btnId = force ? 'btn-drive-force' : 'btn-drive-sync';
      const lineEl = document.getElementById('drive-sync-progress-line');
      activeHeavyScan = 'Google Drive Sync';
      setButtonBusy(btnId, true, force ? 'Her-sync...' : 'Syncen...');
      if (lineEl) {
        lineEl.classList.remove('hidden');
        lineEl.textContent = 'Google Drive map indexeren...';
      }
      ProgressTracker.start(force ? 'Google Drive Volledige Her-sync' : 'Google Drive Incrementele Sync', 100, 'Bestandenlijst ophalen uit Google Drive...');
      showToast('Google Drive sync gestart...', 'info');

      let pollId = null;
      let pollStopped = false;
      let pollInFlight = false;
      try {
        pollId = setInterval(async () => {
          if (pollStopped || pollInFlight) return;
          pollInFlight = true;
          try {
            const pRes = await fetchWithTimeout('/api/drive/sync/progress', {}, 3000);
            if (!pRes.ok || pollStopped) return;
            const p = await pRes.json();
            if (pollStopped) return;
            const total = Number(p.total || 0);
            const processed = Number(p.processed || 0);
            const statsTxt = `${Number(p.synced || 0)} bijgewerkt • ${Number(p.unchanged || 0)} ongewijzigd`;
            if (p.phase === 'listing') {
              ProgressTracker.update(0, 'Bestandenlijst ophalen uit Google Drive...', '', 100);
              if (lineEl) lineEl.textContent = 'Bestandenlijst ophalen uit Google Drive...';
            } else if (total > 0) {
              const fname = p.current_file ? `: ${String(p.current_file).slice(0, 48)}` : '';
              const detail = `Bestand ${processed}/${total}${fname}`;
              ProgressTracker.update(processed, detail, statsTxt, total);
              if (lineEl) lineEl.textContent = `${detail} (${statsTxt})`;
            }
          } catch (e) {}
          finally {
            pollInFlight = false;
          }
        }, 700);

        const res = await fetchWithTimeout(`/api/drive/sync?force=${force ? 'true' : 'false'}`, { method: 'POST' }, 180000);
        pollStopped = true;
        if (pollId) { clearInterval(pollId); pollId = null; }
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        const errCount = Array.isArray(data.errors) ? data.errors.length : 0;
        const msg = `Drive sync klaar: ${data.synced} bijgewerkt, ${data.unchanged} ongewijzigd, ${data.removed} verwijderd${errCount ? ` (${errCount} fouten)` : ''}.`;
        if (lineEl) lineEl.textContent = msg;
        ProgressTracker.finish(msg, errCount > 0 && Number(data.synced || 0) === 0, `${data.total || 0} docs`);
        showToast(msg, errCount ? 'info' : 'success');
        await Promise.all([loadDriveStatus(), loadDocumentsFromServer()]);
      } catch (err) {
        pollStopped = true;
        if (pollId) { clearInterval(pollId); pollId = null; }
        if (lineEl) lineEl.textContent = `Drive sync mislukt: ${err.message}`;
        ProgressTracker.finish(`Drive sync: ${err.message}`, true);
        showToast(`Drive sync: ${err.message}`, 'error');
      } finally {
        pollStopped = true;
        if (pollId) clearInterval(pollId);
        setButtonBusy(btnId, false);
        activeHeavyScan = null;
      }
    }

    function formatHighlightedSnippet(rawSnippet) {
      const escaped = escapeHtml(String(rawSnippet || ''));
      return escaped.replace(/&lt;&lt;([\s\S]*?)&gt;&gt;/g, '<mark class="bg-amber-400/25 text-amber-200 px-0.5 rounded">$1</mark>');
    }

    function renderDocPills() {
      const container = document.getElementById('doc-category-pills');
      if (!container) return;
      container.innerHTML = DOSSIER_CATEGORY_META.map(meta => {
        const count = meta.key === 'ALL' ? driveDocsState.total : Number(driveDocsState.counts[meta.key] || 0);
        const active = driveDocsState.activeCategory === meta.key;
        const cls = active
          ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40'
          : 'bg-obsidian text-slate-400 border-borderSubtle hover:text-slate-200';
        return `<button onclick="setDocCategory('${meta.key}')" class="px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${cls}">${escapeHtml(meta.label)} <span class="font-mono opacity-80">(${count})</span></button>`;
      }).join('');
    }

    function renderDocuments() {
      const container = document.getElementById('documents-container');
      if (!container) return;
      const docs = driveDocsState.documents;
      if (docs.length === 0) {
        const emptyDb = driveDocsState.total === 0;
        container.innerHTML = `
          <div class="col-span-full p-5 rounded-xl bg-obsidian border border-borderSubtle text-center space-y-2">
            <p class="text-sm font-semibold text-white">${emptyDb ? 'Nog geen Google Drive-documenten gesynchroniseerd' : 'Geen documenten gevonden voor deze zoekopdracht'}</p>
            <p class="text-xs text-slate-400 max-w-xl mx-auto">
              ${emptyDb ? 'Zodra je Service Account JSON in /docker/osint/secrets/drive-sa.json staat en de Drive-map als Lezer gedeeld is, klik je op "Sync Google Drive nu" om alle Docs, PDF’s en notities volledig te indexeren.' : 'Probeer een ander trefwoord of kies "Alle" categorieën.'}
            </p>
          </div>`;
        return;
      }

      container.innerHTML = docs.map(doc => {
        const safeUrl = typeof doc.web_view_link === 'string' && /^https?:\/\//i.test(doc.web_view_link) ? doc.web_view_link : '';
        const modDate = doc.drive_modified_time ? String(doc.drive_modified_time).substring(0, 16).replace('T', ' ') : '';
        const pages = doc.page_count ? `${Number(doc.page_count)} pag.` : '';
        const chars = doc.char_count ? `${Math.round(Number(doc.char_count) / 1000 * 10) / 10}k tekens` : '';
        const shortMime = String(doc.mime_type || '').split('.').pop().replace('google-apps', 'gdoc');
        return `
          <article class="bg-obsidian border border-borderSubtle hover:border-cyan-500/40 rounded-xl p-4 space-y-2.5 flex flex-col justify-between transition">
            <div class="space-y-2">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">${escapeHtml(doc.category || 'BRON')}</span>
                  ${doc.folder_path ? `<span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">${escapeHtml(doc.folder_path)}</span>` : ''}
                  <span class="text-[10px] font-mono text-slate-500">${escapeHtml(shortMime)}</span>
                </div>
                <span class="text-[10px] font-mono text-slate-500">${escapeHtml([pages, chars].filter(Boolean).join(' • '))}</span>
              </div>
              <h3 class="text-sm font-bold text-white leading-snug">${escapeHtml(doc.name)}</h3>
              <p class="text-xs text-slate-300 leading-relaxed line-clamp-4">${formatHighlightedSnippet(doc.snippet || '')}</p>
            </div>
            <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-borderSubtle/60">
              <span class="text-[10px] font-mono text-slate-500">${escapeHtml(modDate)}</span>
              <div class="flex items-center gap-2">
                ${safeUrl ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer" class="text-[11px] font-semibold text-slate-400 hover:text-cyan-300 transition">Open in Drive ↗</a>` : ''}
                <button onclick="openDocumentReader(${Number(doc.id)})" class="px-2.5 py-1 rounded bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 border border-cyan-500/30 text-[11px] font-semibold transition">
                  Lees volledig document
                </button>
              </div>
            </div>
          </article>`;
      }).join('');
    }

    async function openDocumentReader(docId) {
      try {
        const res = await fetchWithTimeout(`/api/documents/${encodeURIComponent(docId)}`, {}, 10000);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        activeReaderDoc = await res.json();
        document.getElementById('reader-title').textContent = activeReaderDoc.name || 'Document';
        document.getElementById('reader-cat-badge').textContent = activeReaderDoc.category || 'BRON';
        const parts = [
          activeReaderDoc.folder_path || 'Hoofdmap',
          activeReaderDoc.page_count ? `${activeReaderDoc.page_count} pagina's` : '',
          activeReaderDoc.char_count ? `${Number(activeReaderDoc.char_count).toLocaleString('nl-NL')} tekens` : ''
        ].filter(Boolean);
        document.getElementById('reader-meta-line').textContent = parts.join(' • ');
        document.getElementById('reader-hash-line').textContent = `SHA-256: ${activeReaderDoc.content_sha256 || ''}`;
        const link = document.getElementById('reader-drive-link');
        if (typeof activeReaderDoc.web_view_link === 'string' && /^https?:\/\//i.test(activeReaderDoc.web_view_link)) {
          link.href = activeReaderDoc.web_view_link;
          link.classList.remove('hidden');
        } else {
          link.classList.add('hidden');
        }
        const findInput = document.getElementById('reader-find-input');
        if (findInput) findInput.value = (document.getElementById('doc-search')?.value || '').trim();
        renderDocReaderBody();
        openModal('modal-doc-reader');
      } catch (err) {
        showToast(`Document laden mislukt: ${err.message}`, 'error');
      }
    }

    function renderDocReaderBody() {
      const pre = document.getElementById('reader-body');
      if (!pre || !activeReaderDoc) return;
      const text = String(activeReaderDoc.full_text || '');
      const needle = (document.getElementById('reader-find-input')?.value || '').trim();
      if (!needle) {
        pre.textContent = text;
        return;
      }
      const escapedNeedle = needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const re = new RegExp(escapedNeedle, 'gi');
      const frag = document.createDocumentFragment();
      let lastIdx = 0;
      let match;
      let count = 0;
      while ((match = re.exec(text)) !== null) {
        if (match.index > lastIdx) {
          frag.appendChild(document.createTextNode(text.slice(lastIdx, match.index)));
        }
        const mark = document.createElement('mark');
        mark.className = 'bg-amber-400/30 text-amber-200 px-0.5 rounded';
        mark.textContent = match[0];
        frag.appendChild(mark);
        lastIdx = match.index + match[0].length;
        if (match[0].length === 0) re.lastIndex++;
        if (++count >= 2000) break;
      }
      if (lastIdx < text.length) {
        frag.appendChild(document.createTextNode(text.slice(lastIdx)));
      }
      pre.replaceChildren(frag);
    }

    function copyCurrentDocText() {
      if (!activeReaderDoc) return;
      copyTextToClipboard(String(activeReaderDoc.full_text || ''), 'Volledige documenttekst gekopieerd.');
    }

    async function loadDossierFromServer() {
      try {
        const res = await fetchWithTimeout('/api/dossier?limit=500', {}, 6000);
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const data = await res.json();
        dossierState.total = Number(data.total || 0);
        dossierState.counts = data.counts || {};
        dossierState.items = Array.isArray(data.items) ? data.items : [];
      } catch (e) {
        logConsole('NotebookLM Dossier laden via /api/dossier mislukt.', 'WARN');
      }
      renderDossierPills();
      renderDossierItems();
    }

    function setDossierCategory(cat) {
      dossierState.activeCategory = cat;
      renderDossierPills();
      renderDossierItems();
    }

    function toggleDossierImport(forceState) {
      const panel = document.getElementById('dossier-import-panel');
      if (!panel) return;
      if (typeof forceState === 'boolean') {
        panel.classList.toggle('hidden', !forceState);
      } else {
        panel.classList.toggle('hidden');
      }
    }

    function handleDossierFileUpload(evt) {
      const file = evt.target?.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const textarea = document.getElementById('dossier-import-text');
        if (textarea) textarea.value = String(reader.result || '');
        showToast(`Bestand "${file.name}" ingeladen — klik op Importeer naar PostgreSQL.`, 'info');
      };
      reader.readAsText(file);
    }

    async function submitDossierImport() {
      const textarea = document.getElementById('dossier-import-text');
      const fmtEl = document.getElementById('dossier-import-format');
      const srcEl = document.getElementById('dossier-source-label');
      const replaceEl = document.getElementById('dossier-replace-all');
      const btn = document.getElementById('btn-dossier-submit');
      const content = textarea ? textarea.value : '';
      if (!content.trim()) {
        showToast('Plak eerst JSON of Markdown uit NotebookLM.', 'error');
        return;
      }
      if (replaceEl && replaceEl.checked && !confirm('Alle bestaande items in de PostgreSQL dossier-database vervangen?')) {
        return;
      }
      if (btn) btn.disabled = true;
      try {
        const res = await fetchWithTimeout('/api/dossier/import', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            content,
            format: fmtEl ? fmtEl.value : 'auto',
            source_label: srcEl && srcEl.value.trim() ? srcEl.value.trim() : 'NotebookLM',
            replace_all: Boolean(replaceEl && replaceEl.checked)
          })
        }, 20000);
        const body = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(body.detail || `HTTP ${res.status}`);
        }
        showToast(`Import geslaagd: ${body.inserted} nieuw, ${body.updated} bijgewerkt (totaal ${body.total}).`, 'success');
        if (textarea) textarea.value = '';
        if (replaceEl) replaceEl.checked = false;
        toggleDossierImport(false);
        await loadDossierFromServer();
      } catch (err) {
        showToast(`Import mislukt: ${err.message}`, 'error');
      } finally {
        if (btn) btn.disabled = false;
      }
    }

    async function deleteDossierItem(id) {
      if (!confirm('Dit dossier-item uit PostgreSQL verwijderen?')) return;
      try {
        const res = await fetchWithTimeout(`/api/dossier/${encodeURIComponent(id)}`, { method: 'DELETE' }, 6000);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        showToast('Dossier-item verwijderd.', 'info');
        await loadDossierFromServer();
      } catch (err) {
        showToast(`Verwijderen mislukt: ${err.message}`, 'error');
      }
    }

    function copyNotebookExportPrompt() {
      copyTextToClipboard(NOTEBOOK_EXPORT_PROMPT, 'NotebookLM Export-Prompt gekopieerd! Plak deze in je NotebookLM-chat.');
    }

    function exportDossierJson() {
      window.location.href = '/api/dossier/export';
    }

    function renderDossierPills() {
      updateNavDossierBadge();
      const totalPill = document.getElementById('dossier-total-pill');
      if (totalPill) totalPill.textContent = `${dossierState.total} ITEMS`;

      const container = document.getElementById('dossier-category-pills');
      if (!container) return;
      container.innerHTML = DOSSIER_CATEGORY_META.map(meta => {
        const count = meta.key === 'ALL' ? dossierState.total : Number(dossierState.counts[meta.key] || 0);
        const active = dossierState.activeCategory === meta.key;
        const cls = active
          ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
          : 'bg-obsidian text-slate-400 border-borderSubtle hover:text-slate-200';
        return `<button onclick="setDossierCategory('${meta.key}')" class="px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${cls}">${escapeHtml(meta.label)} <span class="font-mono opacity-80">(${count})</span></button>`;
      }).join('');
    }

    function renderDossierItems() {
      const container = document.getElementById('dossier-items-container');
      if (!container) return;
      const q = (document.getElementById('dossier-search')?.value || '').trim().toLowerCase();
      const filtered = dossierState.items.filter(item => {
        if (dossierState.activeCategory !== 'ALL' && item.category !== dossierState.activeCategory) return false;
        if (!q) return true;
        const hay = [
          item.title,
          item.summary,
          item.body,
          item.source_name,
          item.event_date,
          ...(Array.isArray(item.tags) ? item.tags : [])
        ].join(' ').toLowerCase();
        return hay.includes(q);
      });

      if (filtered.length === 0) {
        const isEmptyDb = dossierState.total === 0;
        container.innerHTML = `
          <div class="col-span-full p-6 rounded-xl bg-surface border border-borderSubtle text-center space-y-3">
            <p class="text-sm font-semibold text-white">${isEmptyDb ? 'Nog geen NotebookLM dossier-items in de database' : 'Geen dossier-items gevonden voor dit filter'}</p>
            <p class="text-xs text-slate-400 max-w-xl mx-auto">
              ${isEmptyDb ? 'Kopieer de NotebookLM Export-Prompt, draai hem in je NotebookLM-notebook en plak of upload het resultaat hier. Alle gegevens blijven veilig op je eigen VPS achter Google-login.' : 'Pas je zoekterm aan of kies "Alle" categorieën.'}
            </p>
            ${isEmptyDb ? `<div class="flex flex-wrap justify-center gap-2 pt-1">
              <button onclick="copyNotebookExportPrompt()" class="px-3 py-1.5 rounded-lg bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 text-xs font-semibold">1. Kopieer Export-Prompt</button>
              <button onclick="toggleDossierImport(true)" class="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold">2. Plak / Upload Import</button>
            </div>` : ''}
          </div>`;
        return;
      }

      container.innerHTML = filtered.map(item => {
        const safeUrl = typeof item.source_url === 'string' && /^https?:\/\//i.test(item.source_url) ? item.source_url : '';
        const tags = Array.isArray(item.tags) ? item.tags : [];
        const hasBody = item.body && item.body.trim() && item.body.trim() !== (item.summary || '').trim();
        return `
          <article class="bg-surface border border-borderSubtle rounded-xl p-4 space-y-2.5 flex flex-col justify-between">
            <div class="space-y-2">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">${escapeHtml(item.category)}</span>
                  <span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-cyan-300">${escapeHtml(item.confidence || 'B2')}</span>
                  ${item.event_date ? `<span class="text-[10px] font-mono text-slate-400">${escapeHtml(item.event_date)}</span>` : ''}
                </div>
                <button onclick="deleteDossierItem(${Number(item.id)})" class="text-[11px] font-mono text-slate-500 hover:text-rose-400 transition" title="Verwijder item">✕</button>
              </div>
              <h3 class="text-sm font-bold text-white leading-snug">
                ${safeUrl ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer" class="hover:text-cyan-300 underline decoration-slate-700">${escapeHtml(item.title)} ↗</a>` : escapeHtml(item.title)}
              </h3>
              ${item.summary ? `<p class="text-xs text-slate-300 leading-relaxed">${escapeHtml(item.summary)}</p>` : ''}
              ${hasBody ? `<details class="text-xs text-slate-400 bg-obsidian rounded-lg p-2.5 border border-borderSubtle"><summary class="cursor-pointer text-cyan-300 font-semibold select-none">Volledige details tonen</summary><div class="mt-2 whitespace-pre-wrap leading-relaxed">${escapeHtml(item.body)}</div></details>` : ''}
            </div>
            <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-borderSubtle/60 text-[10px] font-mono text-slate-500">
              <span>Bron: ${escapeHtml(item.source_name || 'NotebookLM')}</span>
              <div class="flex flex-wrap items-center gap-1">
                ${tags.slice(0, 5).map(t => `<span class="px-1.5 py-0.5 rounded bg-obsidian text-slate-400 border border-borderSubtle">#${escapeHtml(t)}</span>`).join('')}
                <span class="opacity-60">${escapeHtml(String(item.content_hash || '').slice(0, 10))}</span>
              </div>
            </div>
          </article>`;
      }).join('');
    }

    window.addEventListener('DOMContentLoaded', () => {
      updateClocks();
      setInterval(updateClocks, 1000);
      renderAll();
      const gapsBox = document.getElementById('gaps-list-container');
      if (gapsBox) {
        gapsBox.addEventListener('focusout', () => {
          setTimeout(() => {
            const ae = document.activeElement;
            const stillEditing = Boolean(ae && gapsBox.contains(ae) && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.tagName === 'SELECT'));
            if (pendingGapsRerender && !stillEditing) {
              pendingGapsRerender = false;
              renderGaps();
            }
          }, 50);
        });
      }
      document.addEventListener('keydown', event => {
        if (event.key !== 'Escape') return;
        const visibleModals = Array.from(document.querySelectorAll('.fixed.inset-0:not(.hidden)')).filter(el => el.id.startsWith('modal-'));
        const topModal = visibleModals[visibleModals.length - 1];
        if (topModal) closeModal(topModal.id);
      });
      document.querySelectorAll('[id^="modal-"]').forEach(modal => {
        modal.addEventListener('click', event => {
          if (event.target === modal) closeModal(modal.id);
        });
      });
      updateTipPreview();
      loadOperationalStateFromServer();
      loadInitialLiveFeed();
      loadDriveStatus();
      setTimeout(ensureTab7Loaded, 1500);
    });
