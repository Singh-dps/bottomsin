document.addEventListener('DOMContentLoaded', () => {
    fetchRegimeData();
    
    // Refresh button
    const refreshBtn = document.getElementById('refreshBtn');
    refreshBtn.addEventListener('click', () => {
        refreshBtn.classList.add('spinning');
        fetchRegimeData(true).finally(() => {
            refreshBtn.classList.remove('spinning');
        });
    });

    // Auto-refresh every 5 minutes
    setInterval(() => {
        fetchRegimeData();
    }, 5 * 60 * 1000);
});

async function fetchRegimeData(force = false) {
    try {
        const url = force ? '/api/regime?force_refresh=true' : '/api/regime';
        const response = await fetch(url);
        
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        
        const data = await response.json();
        renderDashboard(data);
        
        // Hide loader, show main content
        document.getElementById('loader').classList.add('hidden');
        document.getElementById('errorState').classList.add('hidden');
        document.getElementById('mainContent').classList.remove('hidden');
        
    } catch (e) {
        console.error("Failed to fetch regime data", e);
        document.getElementById('loader').classList.add('hidden');
        document.getElementById('mainContent').classList.add('hidden');
        document.getElementById('errorState').classList.remove('hidden');
        document.getElementById('errorMsgText').textContent = e.message;
    }
}

function renderDashboard(data) {
    // 1. Update Last Updated Time
    const timeStr = new Date().toLocaleTimeString();
    document.getElementById('lastUpdated').textContent = `Last updated: ${timeStr}`;

    // 2. Update Hero Regime
    const hero = document.getElementById('heroRegime');
    const badge = document.getElementById('regimeBadge');
    const title = document.getElementById('regimeTitle');
    const desc = document.getElementById('regimeDesc');

    // Reset classes
    hero.className = 'hero-regime';
    badge.className = 'regime-badge';

    const regime = data.market_regime || 'NORMAL';
    
    switch (regime) {
        case 'BLACK_SWAN':
            hero.classList.add('regime-blackswan');
            badge.classList.add('badge-blackswan');
            badge.textContent = 'EMERGENCY';
            title.textContent = 'Black Swan Detected';
            desc.textContent = 'A catastrophic market event requires immediate hedging or exit.';
            break;
        case 'TOP_FORMING':
            hero.classList.add('regime-top');
            badge.classList.add('badge-top');
            badge.textContent = 'WARNING';
            title.textContent = 'Market Overheated';
            desc.textContent = 'Top forming. Consider reducing exposure and booking profits.';
            break;
        case 'BREAKDOWN':
            hero.classList.add('regime-breakdown');
            badge.classList.add('badge-breakdown');
            badge.textContent = 'ALERT';
            title.textContent = 'Breakdown Started';
            desc.textContent = 'Early warning signs of a correction. Hedge positions.';
            break;
        case 'CRASH_ACTIVE':
            hero.classList.add('regime-crash');
            badge.classList.add('badge-crash');
            badge.textContent = 'MONITORING';
            title.textContent = 'Crash Active';
            desc.textContent = 'Market is crashing. Monitoring for bottom formations to deploy capital.';
            break;
        default:
            hero.classList.add('regime-normal');
            badge.classList.add('badge-normal');
            badge.textContent = 'NORMAL';
            title.textContent = 'Market is Normal';
            desc.textContent = 'No extreme conditions detected. Standard trend environment.';
    }

    // 3. Update Global Markets
    if (data.global_snapshot || data.overnight_signal) {
        updateGlobalSection(data.global_snapshot, data.overnight_signal);
    }

    // 3b. Update Commodities
    if (data.commodity_snapshot) {
        updateCommoditySection(data.commodity_snapshot);
    }

    // 4. Update Cards
    updateBlackSwanCard(data.black_swan);
    updateTopCard(data.top);
    updateBreakdownCard(data.breakdown);
    updateCrashCard(data.crash);

    // 5. Update Bottom Engine
    if (data.bottom_signal) {
        document.getElementById('bottomSignalContainer').classList.remove('hidden');
        updateBottomSignal(data.bottom_signal);
    } else {
        // If not in crash mode and not force-ran, bottom signal might be null
        document.getElementById('bottomSignalContainer').classList.add('hidden');
    }
}

function updateBlackSwanCard(swanData) {
    const list = document.getElementById('listBlackSwan');
    const empty = document.getElementById('emptyBlackSwan');
    const indicator = document.querySelector('#cardBlackSwan .status-indicator');
    
    list.innerHTML = '';
    
    // Safely check for events
    if (swanData && swanData.is_black_swan && swanData.events && swanData.events.length > 0) {
        empty.classList.add('hidden');
        indicator.className = 'status-indicator active-critical';
        
        swanData.events.forEach(ev => {
            const li = document.createElement('li');
            li.className = 'event-item critical';
            li.innerHTML = `${ev.emoji} <strong>${ev.type}</strong><span>${ev.detail}</span>`;
            list.appendChild(li);
        });
    } else {
        empty.classList.remove('hidden');
        indicator.className = 'status-indicator';
    }
}

function updateTopCard(topData) {
    const list = document.getElementById('listTop');
    const criteriaVal = document.getElementById('topCriteria');
    const indicator = document.querySelector('#cardTop .status-indicator');
    
    list.innerHTML = '';
    
    if (topData) {
        criteriaVal.textContent = `${topData.criteria_count}/6`;
        
        if (topData.is_top) {
            indicator.className = 'status-indicator active-warning';
        } else {
            indicator.className = 'status-indicator';
        }

        if (topData.criteria_met) {
            for (const [key, isMet] of Object.entries(topData.criteria_met)) {
                if (isMet) {
                    const li = document.createElement('li');
                    li.className = 'event-item warning';
                    let detailLine = topData.details[key] || '';
                    li.innerHTML = `✅ <strong>${key.replace(/_/g, ' ').toUpperCase()}</strong><span>${detailLine}</span>`;
                    list.appendChild(li);
                }
            }
        }
    }
}

function updateBreakdownCard(bdData) {
    const list = document.getElementById('listBreakdown');
    const criteriaVal = document.getElementById('breakdownCriteria');
    const indicator = document.querySelector('#cardBreakdown .status-indicator');
    
    list.innerHTML = '';
    
    if (bdData) {
        criteriaVal.textContent = `${bdData.criteria_count}/6`;
        
        if (bdData.is_breakdown) {
            indicator.className = 'status-indicator active-danger';
        } else {
            indicator.className = 'status-indicator';
        }

        if (bdData.criteria_met) {
            for (const [key, isMet] of Object.entries(bdData.criteria_met)) {
                if (isMet) {
                    const li = document.createElement('li');
                    li.className = 'event-item danger';
                    let detailLine = bdData.details[key] || '';
                    li.innerHTML = `✅ <strong>${key.replace(/_/g, ' ').toUpperCase()}</strong><span>${detailLine}</span>`;
                    list.appendChild(li);
                }
            }
        }
    }
}

function updateCrashCard(crashData) {
    const list = document.getElementById('listCrash');
    const criteriaVal = document.getElementById('crashCriteria');
    const indicator = document.querySelector('#cardCrash .status-indicator');
    
    list.innerHTML = '';
    
    if (crashData) {
        criteriaVal.textContent = `${crashData.criteria_count}/5`;
        
        if (crashData.is_crash || crashData.crash_active) {
            // Reusing blue/accent for crash to distinguish from breakdown
            indicator.className = 'status-indicator active-warning'; 
            indicator.style.background = 'var(--color-accent)';
            indicator.style.boxShadow = '0 0 10px var(--color-accent)';
        } else {
            indicator.className = 'status-indicator';
            indicator.style = '';
        }

        if (crashData.criteria_met) {
            for (const [key, isMet] of Object.entries(crashData.criteria_met)) {
                if (isMet) {
                    const li = document.createElement('li');
                    li.className = 'event-item';
                    li.style.borderLeftColor = 'var(--color-accent)';
                    let detailLine = crashData.details[key] || '';
                    li.innerHTML = `✅ <strong>${key.replace(/_/g, ' ').toUpperCase()}</strong><span>${detailLine}</span>`;
                    list.appendChild(li);
                }
            }
        }
    }
}

function updateBottomSignal(bottom) {
    // Score
    document.getElementById('bottomGlobalScore').textContent = Math.round(bottom.final_score);
    
    // Badge
    const badge = document.getElementById('bottomActionBadge');
    badge.textContent = bottom.signal_name;
    
    if (bottom.final_score >= 70) {
        badge.className = 'action-badge badge-crash';
    } else if (bottom.final_score >= 50) {
        badge.className = 'action-badge badge-top';
    } else {
        badge.className = 'action-badge badge-normal';
    }

    // Progress Bars
    const techSpan = document.getElementById('scoreTechVal');
    const fundSpan = document.getElementById('scoreFundVal');
    const sentSpan = document.getElementById('scoreSentVal');
    
    const techBar = document.getElementById('barTech');
    const fundBar = document.getElementById('barFund');
    const sentBar = document.getElementById('barSent');

    techSpan.textContent = bottom.technical_score.toFixed(1);
    fundSpan.textContent = bottom.fundamental_score.toFixed(1);
    sentSpan.textContent = bottom.sentiment_score.toFixed(1);

    // Timeout to allow CSS transition to happen if going from 0
    setTimeout(() => {
        techBar.style.width = `${bottom.technical_score}%`;
        fundBar.style.width = `${bottom.fundamental_score}%`;
        sentBar.style.width = `${bottom.sentiment_score}%`;
    }, 50);

    // Action Recs
    document.getElementById('actionDesc').textContent = bottom.signal_action;
    
    const deployText = document.getElementById('actionDeploy');
    if (bottom.suggested_allocation && bottom.suggested_allocation.total_pct > 0) {
        deployText.textContent = `Deploy: ${bottom.suggested_allocation.total_pct}% of crash capital`;
        deployText.classList.remove('hidden');
    } else {
        deployText.classList.add('hidden');
    }
}

// Retry button on error
document.getElementById('retryBtn').addEventListener('click', () => {
    document.getElementById('errorState').classList.add('hidden');
    document.getElementById('loader').classList.remove('hidden');
    fetchRegimeData(true);
});

// ═══════════════════════════════════════════
//  GLOBAL MARKETS
// ═══════════════════════════════════════════

function updateGlobalSection(snapshot, overnight) {
    const strip = document.getElementById('globalStrip');
    const overnightBadge = document.getElementById('overnightBadge');
    const contagionLabel = document.getElementById('contagionLabel');

    // Overnight signal badge
    if (overnight) {
        overnightBadge.textContent = `${overnight.signal} (${overnight.strength})`;
        overnightBadge.className = 'overnight-badge';
        if (overnight.signal === 'BEARISH') {
            overnightBadge.classList.add('bearish');
        } else if (overnight.signal === 'BULLISH') {
            overnightBadge.classList.add('bullish');
        } else {
            overnightBadge.classList.add('neutral');
        }
    }

    // Contagion score (compute from snapshot)
    if (snapshot && snapshot.summary) {
        const s = snapshot.summary;
        const pctRed = s.pct_red || 0;
        const contagionEst = Math.round(pctRed * 100);
        contagionLabel.textContent = `Red: ${s.red_count}/${s.fetched} (${(pctRed * 100).toFixed(0)}%)`;
    }

    // Build tiles
    if (!snapshot || !snapshot.indices) return;
    strip.innerHTML = '';

    // Region order
    const regionOrder = ['US', 'Asia', 'Europe', 'Macro'];
    const regionFlags = {'US': '🇺🇸', 'Asia': '🌏', 'Europe': '🇪🇺', 'Macro': '📊'};

    // Sort indices by region order
    const entries = Object.entries(snapshot.indices);
    entries.sort((a, b) => {
        const ri = regionOrder.indexOf(a[1].region);
        const rj = regionOrder.indexOf(b[1].region);
        return ri - rj;
    });

    for (const [key, idx] of entries) {
        if (idx.status === 'unavailable') continue;

        const tile = document.createElement('div');
        tile.className = 'global-tile';

        // Color class
        if (idx.status === 'red') tile.classList.add('tile-red');
        else if (idx.status === 'green') tile.classList.add('tile-green');
        else tile.classList.add('tile-flat');

        const change1d = idx.change_1d || 0;
        const change5d = idx.change_5d || 0;
        const changeClass = change1d > 0.001 ? 'positive' : change1d < -0.001 ? 'negative' : 'flat';
        const changeSign = change1d >= 0 ? '+' : '';
        const change5dSign = change5d >= 0 ? '+' : '';

        const regionFlag = regionFlags[idx.region] || '🌐';

        // Format price: use commas for large numbers
        let priceStr;
        if (idx.price > 1000) {
            priceStr = idx.price.toLocaleString(undefined, {maximumFractionDigits: 0});
        } else {
            priceStr = idx.price.toFixed(2);
        }

        tile.innerHTML = `
            <div class="tile-region">${regionFlag} ${idx.region}</div>
            <div class="tile-name">${idx.name}</div>
            <div class="tile-price">${priceStr}</div>
            <div class="tile-change ${changeClass}">${changeSign}${(change1d * 100).toFixed(1)}%</div>
            <div class="tile-5d">5D: ${change5dSign}${(change5d * 100).toFixed(1)}%</div>
        `;

        strip.appendChild(tile);
    }
}

// ═══════════════════════════════════════════
//  COMMODITIES
// ═══════════════════════════════════════════

function updateCommoditySection(snapshot) {
    const strip = document.getElementById('commodityStrip');
    const signalBadge = document.getElementById('commoditySignalBadge');

    // India signal badge
    if (snapshot && snapshot.summary) {
        const signal = snapshot.summary.india_signal || 'NEUTRAL';
        signalBadge.textContent = `India: ${signal}`;
        signalBadge.className = 'overnight-badge';
        if (signal === 'BEARISH') {
            signalBadge.classList.add('bearish');
        } else if (signal === 'BULLISH') {
            signalBadge.classList.add('bullish');
        } else {
            signalBadge.classList.add('neutral');
        }
    }

    if (!snapshot || !snapshot.commodities) return;
    strip.innerHTML = '';

    const categoryIcons = {
        'Energy': '⛽', 'Precious Metals': '🥇', 'Industrial Metals': '🔩'
    };

    const impactLabels = {
        'negative': '⚠️ India ↓', 'positive': '✅ India ↑', 'mixed': '🔄 Mixed'
    };

    const impactClasses = {
        'negative': 'impact-negative', 'positive': 'impact-positive', 'mixed': 'impact-mixed'
    };

    // Sort by category then weight
    const entries = Object.entries(snapshot.commodities);
    entries.sort((a, b) => {
        const catOrder = {'Energy': 0, 'Precious Metals': 1, 'Industrial Metals': 2};
        const ca = catOrder[a[1].category] || 99;
        const cb = catOrder[b[1].category] || 99;
        if (ca !== cb) return ca - cb;
        return (b[1].weight || 0) - (a[1].weight || 0);
    });

    for (const [key, c] of entries) {
        if (c.status === 'unavailable') continue;

        const tile = document.createElement('div');
        tile.className = 'global-tile';

        if (c.status === 'red') tile.classList.add('tile-red');
        else if (c.status === 'green') tile.classList.add('tile-green');
        else tile.classList.add('tile-flat');

        const change1d = c.change_1d || 0;
        const change5d = c.change_5d || 0;
        const changeClass = change1d > 0.001 ? 'positive' : change1d < -0.001 ? 'negative' : 'flat';
        const changeSign = change1d >= 0 ? '+' : '';
        const change5dSign = change5d >= 0 ? '+' : '';

        const catIcon = categoryIcons[c.category] || '📦';
        const impactLabel = impactLabels[c.india_impact] || '';
        const impactClass = impactClasses[c.india_impact] || '';

        let priceStr;
        if (c.price > 100) {
            priceStr = c.price.toLocaleString(undefined, {maximumFractionDigits: 1});
        } else {
            priceStr = c.price.toFixed(2);
        }

        tile.innerHTML = `
            <div class="tile-region">${catIcon} ${c.category}</div>
            <div class="tile-name">${c.name}</div>
            <div class="tile-price">$${priceStr}</div>
            <div class="tile-change ${changeClass}">${changeSign}${(change1d * 100).toFixed(1)}%</div>
            <div class="tile-5d">5D: ${change5dSign}${(change5d * 100).toFixed(1)}%</div>
            <div class="tile-impact ${impactClass}">${impactLabel}</div>
        `;

        strip.appendChild(tile);
    }
}
