    // 8. LOGBOEK, NOTEBOOKLM EXPORT & ROOD TIP-PROTOCOL
    // =========================================================================
    function renderLogbook() {
      const container = document.getElementById('logbook-list');
      const colors = {
        GROEN: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
        ORANJE: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
        ROOD: 'bg-rose-500/20 text-rose-300 border-rose-500/40'
      };
      container.innerHTML = appState.logbook.map(entry => `
        <div class="p-3.5 rounded-xl bg-obsidian border border-borderSubtle space-y-1.5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="text-xs font-bold text-white font-mono">${escapeHtml(entry.title)}</span>
            <span class="text-[10px] font-mono font-bold px-2 py-0.5 rounded border ${colors[entry.status] || ''}">${escapeHtml(entry.status)}</span>
          </div>
          <p class="text-xs text-slate-300 leading-relaxed">${escapeHtml(entry.summary)}</p>
        </div>
      `).join('');
    }

    async function logLiveCheckToLogbook(triggerBtn = null) {
      setButtonBusy(triggerBtn, true, 'Opslaan...');
      const num = appState.logbook.length + 1;
      const nowUtc = formatUtcNowShort();
      const count = lastLiveItems.length;
      const summary = `Handmatige controleronde via Command Center v4.5 (${count} live/baseline items). Open gaten: ${appState.gaps.filter(g => g.status !== 'Gesloten').length}/${appState.gaps.length}.`;
      try {
        const res = await fetchWithTimeout('/api/logbook', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ trigger_type: 'MANUAL', stoplicht_status: appState.stoplicht, summary })
        }, 6000);
        if (res.ok) {
          await loadLogbookFromServer();
          document.getElementById('kpi-last-check').textContent = `${nowUtc}`;
          showToast('Controleronde opgeslagen in PostgreSQL logboek.', 'success');
          return;
        }
      } catch (e) {}
      finally {
        setButtonBusy(triggerBtn, false);
      }
      appState.logbook.unshift({ id: 'check-' + Date.now(), title: `Check #${num} — ${nowUtc}`, status: appState.stoplicht, summary });
      saveState();
      renderLogbook();
      document.getElementById('kpi-last-check').textContent = `Check #${num} — ${nowUtc}`;
      showToast(`Check #${num} toegevoegd aan logboek.`, 'success');
    }

    async function runFullOsintCheckAndLog() {
      setButtonBusy('btn-logbook-scan', true, 'Checken...');
      try {
        const ran = await runFullOsintCheck();
        if (ran) await logLiveCheckToLogbook();
      } finally {
        setButtonBusy('btn-logbook-scan', false);
      }
    }

    function buildNotebookMarkdown() {
      const now = new Date().toISOString();
      let md = `# OSINT Command Center v4.5 — Export Nederlandse CrimeDesk\n`;
      md += `**Exportdatum (UTC):** ${now}\n**Huidige Stoplichtstatus:** ${appState.stoplicht}\n\n`;
      md += `## 0. €2M Tiproute — Beslisklaar overzicht\n\n\`\`\`text\n${buildTipRouteBriefing()}\n\`\`\`\n\n`;
      md += `## 1. Monitoring Logboek\n`;
      appState.logbook.forEach(l => {
        md += `- **${l.title}** [${l.status}]: ${l.summary}\n`;
      });
      md += `\n## 2. Status 10 Kritieke Inlichtingengaten\n`;
      appState.gaps.forEach(g => {
        md += `- **#${g.id} [${g.priority}] (${g.status}):** ${g.title} — *Notitie:* ${g.notes}\n`;
      });
      md += `\n## 3. Bewijskluis (Berkeley Protocol / SHA-256)\n`;
      appState.vault.forEach(v => {
        md += `- **[${v.admiralty}] ${v.title}** (${v.type}, ${v.timestamp})\n  - ${v.desc}\n  - URL: ${v.url || 'n.v.t.'} | SHA-256: \`${v.hash}\`\n`;
      });
      return md;
    }

    function copyNotebookMarkdown() {
      copyTextToClipboard(buildNotebookMarkdown(), 'NotebookLM Markdown gekopieerd!');
    }

    function exportNotebookMarkdown(download = true) {
      const md = buildNotebookMarkdown();
      if (download) {
        const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `Nederlandse_CrimeDesk_Export_${new Date().toISOString().substring(0, 10)}.md`;
        a.click();
        showToast('Markdown-rapport gedownload (.md).', 'success');
      } else {
        copyTextToClipboard(md, 'Markdown gekopieerd!');
      }
    }

    function getTipFormData() {
      const value = id => document.getElementById(id)?.value.trim() || '';
      return {
        wie: value('tip-wie'),
        wat: value('tip-wat'),
        wanneer: value('tip-wanneer'),
        waar: value('tip-waar'),
        bewijs: value('tip-bewijs'),
        onzekerheid: value('tip-onzekerheid'),
        contact: value('tip-contact')
      };
    }

    function getTipQuality(data) {
      const checks = [
        { key: 'wie', label: 'Wie is waargenomen', complete: data.wie.length >= 3, weight: 15, required: true },
        { key: 'wat', label: 'Feitelijke waarneming', complete: data.wat.length >= 20, weight: 20, required: true },
        { key: 'wanneer', label: 'Datum, tijd en zone', complete: data.wanneer.length >= 6 && /\d/.test(data.wanneer), weight: 20, required: true },
        { key: 'waar', label: 'Specifieke locatie', complete: data.waar.length >= 5, weight: 20, required: true },
        { key: 'bewijs', label: 'Bron of identifier', complete: data.bewijs.length >= 10, weight: 20, required: true },
        { key: 'onzekerheid', label: 'Onzekerheden benoemd', complete: data.onzekerheid.length >= 3, weight: 5, required: false }
      ];
      return {
        checks,
        score: checks.reduce((sum, check) => sum + (check.complete ? check.weight : 0), 0),
        coreComplete: checks.filter(check => check.required).every(check => check.complete)
      };
    }

    function buildTipCoreSentence(data = getTipFormData()) {
      if (!data.wat && !data.wanneer && !data.waar) return '';
      const observation = (data.wat || 'Feitelijke waarneming nog niet ingevuld').replace(/\s+/g, ' ').replace(/[.]+$/, '');
      const parts = [`${data.wie || 'Gemelde persoon'}: ${observation}`];
      if (data.wanneer) parts.push(`tijdstip ${data.wanneer}`);
      if (data.waar) parts.push(`locatie ${data.waar}`);
      if (data.bewijs) parts.push('ondersteunende bronnen en identifiers zijn toegevoegd');
      return parts.join('; ') + '.';
    }

    function setTipButtonState(button, enabled, primary = false) {
      if (!button) return;
      button.disabled = !enabled;
      const base = 'min-h-11 px-4 py-2 rounded-lg text-xs font-bold transition ';
      if (!enabled) {
        button.className = base + (primary ? 'bg-rose-600/40 text-rose-200/50' : 'bg-slate-800 text-slate-500') + ' disabled:cursor-not-allowed';
      } else {
        button.className = base + (primary ? 'bg-rose-600 hover:bg-rose-500 active:bg-rose-700 text-white cursor-pointer' : 'bg-surfaceLight hover:bg-slate-700 border border-borderSubtle text-white cursor-pointer');
      }
    }

    function updateTipPreview() {
      const scoreEl = document.getElementById('tip-score-value');
      if (!scoreEl) return;
      const data = getTipFormData();
      const quality = getTipQuality(data);
      const allOpsecChecked = Array.from(document.querySelectorAll('.opsec-cb')).every(cb => cb.checked);
      const missing = quality.checks.filter(check => check.required && !check.complete).map(check => check.label.toLowerCase());
      const coreSentence = buildTipCoreSentence(data);

      scoreEl.textContent = `${quality.score}%`;
      scoreEl.className = `reward-number font-mono text-3xl font-bold ${quality.coreComplete ? 'text-emerald-300' : 'text-cyan-300'}`;
      document.getElementById('tip-score-bar').style.width = `${quality.score}%`;
      document.getElementById('tip-score-bar').className = `h-full transition-all duration-200 ${quality.coreComplete ? 'bg-emerald-400' : 'bg-cyan-400'}`;
      const progress = document.getElementById('tip-score-progress');
      progress.setAttribute('aria-valuenow', String(quality.score));
      document.getElementById('tip-score-label').textContent = quality.coreComplete
        ? 'Kern compleet — controleer inhoud en bronnen'
        : 'Concept — kerngegevens ontbreken';
      document.getElementById('tip-quality-list').innerHTML = quality.checks.map(check => `
        <div class="flex items-center gap-2 text-[11px] ${check.complete ? 'text-emerald-300' : 'text-slate-400'}">
          <span class="w-8 shrink-0 font-mono text-[9px] font-bold">${check.complete ? 'OK' : 'NOG'}</span>
          <span>${escapeHtml(check.label)}${check.required ? '' : ' (optioneel)'}</span>
        </div>`).join('');
      document.getElementById('tip-kernzin').textContent = coreSentence || 'Vul de waarneming, datum en locatie in om een kernzin te maken.';
      document.getElementById('tip-preview').textContent = buildRedTipText(data);

      const missingParts = [];
      if (missing.length) missingParts.push(`Nog aanvullen: ${missing.join(', ')}.`);
      if (!allOpsecChecked) missingParts.push('Rond alle vier veiligheidscontroles af.');
      if (!missingParts.length && !data.onzekerheid) missingParts.push('Kern compleet. Benoem bij voorkeur ook resterende onzekerheden.');
      if (!missingParts.length) missingParts.push('Gereed om te kopiëren of in je eigen e-mailprogramma te openen. Verzending gebeurt pas door jou.');
      const missingEl = document.getElementById('tip-missing');
      missingEl.textContent = missingParts.join(' ');
      missingEl.className = `text-[11px] leading-relaxed ${quality.coreComplete && allOpsecChecked ? 'text-emerald-200' : 'text-amber-200'}`;

      setTipButtonState(document.getElementById('btn-copy-tip'), allOpsecChecked, false);
      setTipButtonState(document.getElementById('btn-mailto-tip'), allOpsecChecked && quality.coreComplete, true);
    }

    function checkOpsecReady() {
      updateTipPreview();
    }

    function buildRedTipText(data = getTipFormData()) {
      const empty = '[niet ingevuld]';
      const core = buildTipCoreSentence(data) || empty;
      const allOpsecChecked = Array.from(document.querySelectorAll('.opsec-cb')).every(cb => cb.checked);
      const opsecStatus = allOpsecChecked
        ? 'OPSEC-checklist in het tipformulier bevestigd. Volgens tipgever niet publiekelijk gedeeld en geen contact met verdachten of het netwerk gezocht.'
        : 'OPSEC-checklist nog niet volledig bevestigd; dit concept is nog niet verzendklaar.';
      return `ONDERWERP: Actuele locatie-/reistip Jos Leijdekkers buiten Sierra Leone\n\nKERN\n${core}\n\nFEITELIJKE WAARNEMING\nWie: ${data.wie || empty}\nWat: ${data.wat || empty}\nWanneer (inclusief tijdzone): ${data.wanneer || empty}\nWaar: ${data.waar || empty}\n\nONDERSTEUNEND BEWIJS / BRONNEN\n${data.bewijs || empty}\n\nONZEKERHEDEN / NOG TE CONTROLEREN\n${data.onzekerheid || empty}\n\nCONTACTGEGEVENS TIPGEVER (OPTIONEEL)\n${data.contact || 'Niet vermeld'}\n\nVEILIGHEID\n${opsecStatus}\n\n[Concept uit OSINT Command Center. Niet automatisch verzonden. De politie beoordeelt de tip en eventuele beloning.]`;
    }

    function copyRedTip() {
      copyTextToClipboard(buildRedTipText(), 'Volledige politiebriefing gekopieerd.');
    }

    function launchMailtoTip() {
      const data = getTipFormData();
      const allOpsecChecked = Array.from(document.querySelectorAll('.opsec-cb')).every(cb => cb.checked);
      if (!allOpsecChecked || !getTipQuality(data).coreComplete) {
        showToast('Rond eerst de veiligheidscontroles en verplichte kerngegevens af.', 'warn');
        return;
      }
      const subject = encodeURIComponent('Actuele locatie-/reistip Jos Leijdekkers buiten Sierra Leone');
      const body = encodeURIComponent(buildRedTipText(data));
      window.location.href = `mailto:tips-jos@politie.nl?subject=${subject}&body=${body}`;
    }

    // =========================================================================
