window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    const { api, API } = ns.services;

    function createRuntimeFeature() {
        return {
            async init() {
                window.addEventListener('auth-expired', () => {
                    this.authenticated = false;
                    this.chatLoading = false;
                    this.chatController = null;
                    this.toast('Phiên đăng nhập đã hết hạn', 'warning');
                });

                await this.checkAuth();

                if (!this.authenticated) {
                    this.addLog('Waiting for login...', 'info');
                    return;
                }

                await this._initDashboard();
            },

            async _initDashboard() {
                this.addLog('Dashboard initializing...', 'info');
                await this.checkHealth();
                if (this.connected) {
                    this.addLog('Connected to server', 'success');
                    await Promise.all([
                        this.loadBots(),
                        this.loadSchedules(),
                        this.loadConfig(),
                        this.loadModelOptions(),
                        this.loadProviders(),
                        this.loadChannels(),
                        this.ensureChatSession(),
                    ]);
                    this.connectSSE();
                } else {
                    this.addLog('Server not responding', 'error');
                    this._startPolling();
                }
            },

            async checkHealth() {
                try {
                    await api('/health');
                    this.connected = true;
                    return true;
                } catch {
                    this.connected = false;
                    return false;
                }
            },

            connectSSE() {
                if (this._eventSource) {
                    this._eventSource.close();
                }

                const es = new EventSource(`${API}/api/events`);
                this._eventSource = es;

                es.addEventListener('connected', () => {
                    this.sseConnected = true;
                    this.addLog('SSE stream connected', 'success');
                });

                es.addEventListener('bot-status', (event) => {
                    const data = JSON.parse(event.data);
                    this._handleBotEvent(data);
                });

                es.addEventListener('schedule-update', (event) => {
                    const data = JSON.parse(event.data);
                    this._handleScheduleEvent(data);
                });

                es.addEventListener('config-change', (event) => {
                    const data = JSON.parse(event.data);
                    this.addLog(`Config changed: ${data.key}`, 'info');
                    this.toast(`Config updated: ${data.key}`, 'info');
                });

                es.addEventListener('audit', (event) => {
                    const data = JSON.parse(event.data);
                    const action = data.action || 'unknown';
                    const detail = data.username ? ` (${data.username})` : '';
                    this.addLog(`Audit: ${action}${detail}`, 'warning');
                    if (action === 'user_paired' || action === 'user_unpaired') {
                        this.loadChannels();
                        if (action === 'user_paired' && data.channel) {
                            this.channels[data.channel].activeCode = null;
                            this.channels[data.channel].countdown = 0;
                            this.toast(`${data.username || data.chat_id} đã pair ${data.channel}!`, 'success');
                        }
                    }
                });

                es.onerror = () => {
                    this.sseConnected = false;
                    if (!this._pollingInterval) {
                        this._startPolling();
                    }
                };

                es.onopen = () => {
                    this.sseConnected = true;
                    this._stopPolling();
                };
            },

            _handleBotEvent(data) {
                const idx = this.bots.findIndex((bot) => bot.name === data.name);
                if (idx !== -1) {
                    this.bots[idx] = { ...this.bots[idx], ...data };
                } else {
                    this.bots.push(data);
                }
                const msg = `Bot '${data.name}' ${data.action}`;
                this.addLog(msg, data.action === 'error' ? 'error' : 'success');
                this.toast(msg, data.action === 'error' ? 'error' : 'success');
            },

            _handleScheduleEvent(data) {
                this.loadSchedules();
                const msg = `Schedule ${data.action}: ${data.description || data.job_id}`;
                this.addLog(msg, 'info');
                this.toast(msg, 'info');
            },

            _startPolling() {
                if (this._pollingInterval) return;
                this._pollingInterval = setInterval(async () => {
                    await this.checkHealth();
                    if (this.connected) {
                        await this.loadBots();
                    }
                }, 5000);
            },

            _stopPolling() {
                if (this._pollingInterval) {
                    clearInterval(this._pollingInterval);
                    this._pollingInterval = null;
                }
            },
        };
    }

    ns.createRuntimeFeature = createRuntimeFeature;
})(window.KakaDashboard);
