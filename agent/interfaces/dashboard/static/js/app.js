/**
 * Kaka-Agent Dashboard JavaScript
 */

const API_BASE = '';

// ===================== Utilities =====================

function log(message, type = 'info') {
    const logsContent = document.getElementById('logsContent');
    const entry = document.createElement('p');
    entry.className = `log-entry ${type}`;
    entry.textContent = `[${new Date().toLocaleTimeString()}] ${message}`;
    logsContent.appendChild(entry);
    logsContent.scrollTop = logsContent.scrollHeight;
}

async function apiRequest(endpoint, method = 'GET', body = null) {
    try {
        const options = {
            method,
            headers: {
                'Content-Type': 'application/json',
            },
        };

        if (body) {
            options.body = JSON.stringify(body);
        }

        const response = await fetch(`${API_BASE}${endpoint}`, options);

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Request failed');
        }

        return await response.json();
    } catch (error) {
        log(`API Error: ${error.message}`, 'error');
        throw error;
    }
}

// ===================== Bot Management =====================

async function startBot(name) {
    log(`Starting ${name} bot...`);
    try {
        const result = await apiRequest(`/api/bots/${name}/start`, 'POST');
        log(result.message, result.status === 'running' ? 'success' : 'error');
        await refreshBotStatus();
    } catch (error) {
        log(`Failed to start ${name}: ${error.message}`, 'error');
    }
}

async function stopBot(name) {
    log(`Stopping ${name} bot...`);
    try {
        const result = await apiRequest(`/api/bots/${name}/stop`, 'POST');
        log(result.message, 'success');
        await refreshBotStatus();
    } catch (error) {
        log(`Failed to stop ${name}: ${error.message}`, 'error');
    }
}

async function refreshBotStatus() {
    try {
        const result = await apiRequest('/api/bots');

        result.bots.forEach(bot => {
            updateBotCard(bot);
        });
    } catch (error) {
        // Bots not registered yet, show default state
    }
}

function updateBotCard(bot) {
    const card = document.querySelector(`.bot-card[data-bot="${bot.name}"]`);
    if (!card) return;

    // Update status
    const statusEl = card.querySelector('.bot-status');
    statusEl.className = `bot-status ${bot.status}`;
    statusEl.textContent = bot.status.charAt(0).toUpperCase() + bot.status.slice(1);

    // Update stats
    const messagesEl = document.getElementById(`${bot.name}-messages`);
    if (messagesEl) {
        messagesEl.textContent = bot.message_count || 0;
    }

    const uptimeEl = document.getElementById(`${bot.name}-uptime`);
    if (uptimeEl) {
        if (bot.started_at) {
            const started = new Date(bot.started_at);
            const duration = Math.floor((Date.now() - started) / 1000);
            uptimeEl.textContent = formatDuration(duration);
        } else {
            uptimeEl.textContent = '-';
        }
    }
}

function formatDuration(seconds) {
    if (seconds < 60) return `${seconds}s`;
    if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
    return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`;
}

// ===================== Config Management =====================

async function saveConfig(key, value) {
    if (!value) {
        log(`Empty value for ${key}`, 'error');
        return;
    }

    try {
        await apiRequest('/api/config', 'POST', { key, value });
        log(`Config saved: ${key}`, 'success');
    } catch (error) {
        log(`Failed to save config: ${error.message}`, 'error');
    }
}

async function loadConfig() {
    try {
        const config = await apiRequest('/api/config');

        // Set form values (but don't show tokens)
        const provider = config.agent?.default_provider;
        if (provider) {
            document.getElementById('defaultProvider').value = provider;
        }

        log('Configuration loaded', 'success');
    } catch (error) {
        log('Could not load configuration', 'error');
    }
}

// ===================== Health Check =====================

async function checkHealth() {
    const statusIndicator = document.getElementById('serverStatus');

    try {
        await apiRequest('/health');
        statusIndicator.className = 'status-indicator connected';
        statusIndicator.innerHTML = '<span class="status-dot"></span><span>Connected</span>';
        return true;
    } catch (error) {
        statusIndicator.className = 'status-indicator';
        statusIndicator.innerHTML = '<span class="status-dot"></span><span>Disconnected</span>';
        return false;
    }
}

// ===================== Initialization =====================

async function init() {
    log('Dashboard initializing...');

    // Check server health
    const healthy = await checkHealth();

    if (healthy) {
        log('Connected to server', 'success');
        await loadConfig();
        await refreshBotStatus();
    } else {
        log('Server not responding', 'error');
    }

    // Periodic refresh
    setInterval(async () => {
        await checkHealth();
        await refreshBotStatus();
    }, 5000);
}

// Start on page load
document.addEventListener('DOMContentLoaded', init);
