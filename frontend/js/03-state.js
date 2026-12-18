    // 3. STATE MANAGEMENT (LOCALSTORAGE)
    // =========================================================================
    const STORAGE_KEY = 'crimeDesk_v45_state';
    let appState = loadState();
    let currentTemaFilter = 'ALL';
    let lastLiveItems = [];

    function loadState() {
      try {
        const raw = localStorage.getItem(STORAGE_KEY);
        if (raw) return JSON.parse(raw);
      } catch (e) {}
      return {
        stoplicht: 'ORANJE',
        gaps: JSON.parse(JSON.stringify(DEFAULT_GAPS)),
        vault: JSON.parse(JSON.stringify(DEFAULT_VAULT)),
        logbook: JSON.parse(JSON.stringify(DEFAULT_LOGBOOK)),
        geminiApiKey: ''
      };
    }

    function saveState() {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(appState));
      } catch (e) {
        showToast('Opslaan in localStorage mislukt.', 'error');
      }
    }

    function executeResetBaseline() {
      localStorage.removeItem(STORAGE_KEY);
      appState = loadState();
      closeModal('modal-settings');
      document.getElementById('reset-confirm-box').classList.add('hidden');
      renderAll();
      showToast('Alle gegevens hersteld naar Check #2 Baseline.', 'info');
    }

    // =========================================================================
