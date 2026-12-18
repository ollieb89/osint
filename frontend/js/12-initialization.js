    // 9. INITIALIZATION
    // =========================================================================
    function renderAll() {
      renderStoplicht();
      renderBaselineFeed();
      renderLiveFeed([]);
      renderTemaMatrix();
      renderGaps();
      renderTemaLiveFindings();
      renderMaritimeLiveFindings();
      renderVaultPendingBanner();
      selectGraphNode('leijdekkers');
      renderMaritimeTable();
      renderVault();
      renderLogbook();
    }

    // =========================================================================
