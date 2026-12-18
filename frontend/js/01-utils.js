    // 1. SECURITY & UTILITY HELPERS
    // =========================================================================
    function escapeHtml(str) {
      if (str === null || str === undefined) return '';
      return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    function showToast(message, type = 'info') {
      const container = document.getElementById('toast-container');
      const colors = {
        info: 'bg-surface border-cyan-500/50 text-cyan-200',
        success: 'bg-surface border-emerald-500/50 text-emerald-200',
        warn: 'bg-surface border-amber-500/50 text-amber-200',
        error: 'bg-surface border-rose-500/50 text-rose-200'
      };
      const el = document.createElement('div');
      el.className = `pointer-events-auto px-4 py-2.5 rounded-xl border shadow-xl text-xs font-semibold transition-all duration-300 ${colors[type] || colors.info}`;
      el.textContent = message;
      container.appendChild(el);
      setTimeout(() => {
        el.style.opacity = '0';
        setTimeout(() => el.remove(), 300);
      }, 3200);
    }

    function copyTextToClipboard(text, successMsg = 'Gekopieerd naar klembord') {
      const textarea = document.createElement('textarea');
      textarea.value = text;
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      try {
        document.execCommand('copy');
        showToast(successMsg, 'success');
      } catch (err) {
        showToast('Kopiëren mislukt — selecteer handmatig.', 'error');
      }
      document.body.removeChild(textarea);
    }

    async function computeSha256(message) {
      const msgBuffer = new TextEncoder().encode(message);
      const hashBuffer = await crypto.subtle.digest('SHA-256', msgBuffer);
      const hashArray = Array.from(new Uint8Array(hashBuffer));
      return hashArray.map(b => b.toString(16).padStart(2, '0')).join('');
    }

    function logConsole(msg, level = 'INFO') {
      const el = document.getElementById('engine-console');
      if (!el) return;
      const now = new Date().toISOString().substring(11, 19);
      const colors = { INFO: 'text-slate-300', OK: 'text-emerald-400', WARN: 'text-amber-400', ERR: 'text-rose-400' };
      const line = document.createElement('div');
      line.className = colors[level] || 'text-slate-300';
      line.textContent = `[${now} UTC] [${level}] ${msg}`;
      el.appendChild(line);
      el.scrollTop = el.scrollHeight;
    }

    function clearConsoleLog() {
      const el = document.getElementById('engine-console');
      if (el) el.innerHTML = '<div class="text-slate-500">[SYSTEM] Console gewist.</div>';
    }

    // =========================================================================
