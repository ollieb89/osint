    // 4. CLOCKS, NAVIGATION & MODALS
    // =========================================================================
    function updateClocks() {
      const now = new Date();
      const utcEl = document.getElementById('clock-utc');
      const cetEl = document.getElementById('clock-cet');
      if (utcEl) utcEl.textContent = now.toISOString().substring(11, 19);
      if (cetEl) {
        cetEl.textContent = now.toLocaleTimeString('nl-NL', { timeZone: 'Europe/Amsterdam', hour12: false });
      }
    }

    let tab7Loaded = false;
    let tab7Loading = false;

    async function ensureTab7Loaded() {
      if (tab7Loaded || tab7Loading) return;
      tab7Loading = true;
      try {
        await Promise.all([loadDocumentsFromServer(), loadDossierFromServer()]);
        if (driveDocsState.documents.length > 0 || dossierState.items.length > 0 || driveDocsState.total > 0 || dossierState.total > 0) {
          tab7Loaded = true;
        }
      } finally {
        tab7Loading = false;
      }
    }

    function switchTab(tabId) {
      document.querySelectorAll('.tab-panel').forEach(p => p.classList.add('hidden'));
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      const target = document.getElementById(tabId);
      if (target) target.classList.remove('hidden');
      const btn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
      if (btn) btn.classList.add('active');
      if (tabId === 'tab-dossier') ensureTab7Loaded();
    }

    let modalReturnFocus = null;

    function openModal(id) {
      const el = document.getElementById(id);
      if (!el) return;
      modalReturnFocus = document.activeElement;
      el.classList.remove('hidden');
      document.body.classList.add('overflow-hidden');
      if (id === 'modal-settings') {
        document.getElementById('setting-gemini-key').value = appState.geminiApiKey || '';
      }
      if (id === 'modal-rood') updateTipPreview();
      requestAnimationFrame(() => {
        const firstControl = el.querySelector('[aria-label="Sluit tipformulier"], button, input, textarea, select, a[href]');
        if (firstControl) firstControl.focus();
      });
    }

    function closeModal(id) {
      const el = document.getElementById(id);
      if (!el) return;
      el.classList.add('hidden');
      if (!document.querySelector('.fixed.inset-0:not(.hidden)')) document.body.classList.remove('overflow-hidden');
      if (modalReturnFocus && modalReturnFocus.isConnected) modalReturnFocus.focus();
      modalReturnFocus = null;
    }

    function toggleDiagnostics() {
      document.getElementById('diagnostics-panel').classList.toggle('hidden');
    }

    function saveSettings() {
      appState.geminiApiKey = document.getElementById('setting-gemini-key').value.trim();
      saveState();
      closeModal('modal-settings');
      showToast('Instellingen opgeslagen.', 'success');
    }

    async function cycleStoplicht() {
      const order = ['GROEN', 'ORANJE', 'ROOD'];
      const next = order[(order.indexOf(appState.stoplicht) + 1) % order.length];
      appState.stoplicht = next;
      saveState();
      renderStoplicht();
      try {
        await fetchWithTimeout('/api/state/stoplicht', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ stoplicht: next })
        }, 5000);
      } catch (e) {}
      showToast(`Stoplichtstatus gewijzigd naar ${next}`, next === 'ROOD' ? 'error' : next === 'ORANJE' ? 'warn' : 'success');
    }

    function renderStoplicht() {
      const badge = document.getElementById('stoplicht-badge');
      const dot = document.getElementById('stoplicht-dot');
      const label = document.getElementById('stoplicht-label');
      const kpiText = document.getElementById('kpi-stoplicht-text');
      const kpiSub = document.getElementById('kpi-stoplicht-sub');
      const kpiNote = document.getElementById('kpi-stoplicht-note');
      const cfg = {
        GROEN: {
          badge: 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300',
          dot: 'bg-emerald-400',
          text: 'GROEN — Baseline',
          sub: 'Baseline',
          note: 'Reguliere monitoring actief; geen verhoogde escalatie.',
          kpi: 'text-emerald-400'
        },
        ORANJE: {
          badge: 'bg-amber-500/15 border-amber-500/40 text-amber-300',
          dot: 'bg-amber-400',
          text: 'ORANJE — Verhoogde Aandacht',
          sub: 'Verhoogde Aandacht',
          note: 'Geen directe ROOD-drempel buiten SL bereikt.',
          kpi: 'text-amber-400'
        },
        ROOD: {
          badge: 'bg-rose-500/20 border-rose-500/60 text-rose-300',
          dot: 'bg-rose-500',
          text: 'ROOD — Meldingsdrempel Bereikt',
          sub: 'Meldingsdrempel Bereikt',
          note: 'Directe escalatie actief — verifieer spoor buiten Sierra Leone.',
          kpi: 'text-rose-400'
        }
      }[appState.stoplicht];

      badge.className = `flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-semibold transition ${cfg.badge}`;
      dot.className = `w-2.5 h-2.5 rounded-full pulse-dot ${cfg.dot}`;
      label.textContent = cfg.text;
      kpiText.className = `text-xl font-extrabold ${cfg.kpi}`;
      kpiText.textContent = appState.stoplicht;
      if (kpiSub) kpiSub.textContent = cfg.sub;
      if (kpiNote) kpiNote.textContent = cfg.note;
    }

    // =========================================================================
