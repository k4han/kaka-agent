/**
 * Kaka-Agent Dashboard — Alpine.js + SSE
 */

const API = '';

// ===================== API Helper =====================

async function api(endpoint, method = 'GET', body = null) {
    const opts = {
        method,
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',  // Include cookies
    };
    if (body) opts.body = JSON.stringify(body);
    const res = await fetch(`${API}${endpoint}`, opts);
    if (res.status === 401) {
        // Session expired — trigger re-auth
        window.dispatchEvent(new CustomEvent('auth-expired'));
        throw new Error('Session expired');
    }
    if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || 'Request failed');
    }
    return res.json();
}

// ===================== Alpine Dashboard Component =====================

function dashboard() {
    return {
        // ── Navigation ──
        page: 'overview',
        sidebarCollapsed: false,
        mobileMenuOpen: false,
        pageTitles: {
            overview: 'Overview',
            chat: 'Admin Chat',
            bots: 'Messenger Bots',
            schedules: 'Scheduled Tasks',
            config: 'Configuration',
            providers: 'Providers',
            channels: 'Channels',
            logs: 'Logs',
        },

        // ── Auth State ──
        authenticated: false,
        mustChangePassword: false,
        loginUsername: 'admin',
        loginPassword: '',
        loginError: '',
        loginLoading: false,
        showChangePassword: false,
        oldPassword: '',
        newPassword: '',
        confirmPassword: '',
        changePasswordError: '',
        changePasswordLoading: false,

        // ── Connection ──
        connected: false,
        sseConnected: false,
        _eventSource: null,

        // ── Data ──
        bots: [],
        schedules: [],
        logs: [],
        toasts: [],
        _toastId: 0,

        // ── Channels (Pairing) ──
        channels: {
            telegram: { users: [], activeCode: null, countdown: 0 },
            discord: { users: [], activeCode: null, countdown: 0 },
        },
        _countdownIntervals: {},

        // ── Schedule Form ──
        showScheduleForm: false,
        scheduleForm: {
            task: '',
            schedule_type: 'cron',
            interface_type: 'telegram',
            chat_id: '',
            description: '',
            user_id: 'dashboard',
            cron_hour: null,
            cron_minute: 0,
            cron_day_of_week: '*',
            interval_hours: 0,
            interval_minutes: 30,
            delay_minutes: 5,
        },

        // ── Config Form ──
        configForm: {
            telegramToken: '',
            discordToken: '',
            telegramEnabled: false,
            discordEnabled: false,
            defaultModel: '',
            workingDir: '',
            recursionLimit: 100,
            telegramTrimEnabled: true,
            telegramTrimMaxTokens: 48000,
            telegramTrimStrategy: 'last',
            discordTrimEnabled: true,
            discordTrimMaxTokens: 48000,
            discordTrimStrategy: 'last',
            dashboardHost: 'localhost',
            dashboardPort: 8000,
            acpEnabled: true,
            schedulerTimezone: 'Asia/Ho_Chi_Minh',
            schedulerMaxJobs: 20,
        },
        providers: [],
        builtinProviders: [],
        editingProviderId: '',
        providersLoading: false,
        providerForm: {
            type: 'builtin',
            builtinKey: '',
            providerId: '',
            displayName: '',
            baseUrl: '',
            apiKey: '',
            modelsText: '',
            enabled: true,
        },
        modelOptions: [],
        chatMessages: [],
        chatInput: '',
        chatLoading: false,
        chatError: '',
        chatSessionId: localStorage.getItem('kaka-dashboard-chat-session') || '',
        chatController: null,

        // ── Lifecycle ──
        async init() {
            // Listen for auth expiry from API helper
            window.addEventListener('auth-expired', () => {
                this.authenticated = false;
                this.chatLoading = false;
                this.chatController = null;
                this.toast('Phi\u00ean \u0111\u0103ng nh\u1eadp \u0111\u00e3 h\u1ebft h\u1ea1n', 'warning');
            });

            // Check auth status first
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
                    this.ensureChatSession(),
                ]);
                this.connectSSE();
            } else {
                this.addLog('Server not responding', 'error');
                // Fallback polling
                this._startPolling();
            }
        },

        // ── Auth ──
        async checkAuth() {
            try {
                const res = await fetch(`${API}/api/auth/status`, { credentials: 'same-origin' });
                const data = await res.json();
                this.authenticated = data.authenticated;
                this.mustChangePassword = data.must_change_password;
                if (this.authenticated && this.mustChangePassword) {
                    this.showChangePassword = true;
                }
            } catch {
                this.authenticated = false;
            }
        },

        async login() {
            this.loginError = '';
            this.loginLoading = true;
            try {
                const res = await fetch(`${API}/api/auth/login`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    credentials: 'same-origin',
                    body: JSON.stringify({
                        username: this.loginUsername,
                        password: this.loginPassword
                    }),
                });
                const data = await res.json();
                if (res.ok && data.ok) {
                    this.authenticated = true;
                    this.loginPassword = '';
                    this.mustChangePassword = data.must_change_password;
                    if (this.mustChangePassword) {
                        this.showChangePassword = true;
                    }
                    await this._initDashboard();
                } else {
                    this.loginError = data.detail || data.error || '\u0110\u0103ng nh\u1eadp th\u1ea5t b\u1ea1i';
                }
            } catch (e) {
                this.loginError = e.message || '\u004c\u1ed7i k\u1ebft n\u1ed1i';
            } finally {
                this.loginLoading = false;
            }
        },

        async changePassword() {
            this.changePasswordError = '';

            if (this.newPassword.length < 4) {
                this.changePasswordError = 'M\u1eadt kh\u1ea9u m\u1edbi ph\u1ea3i c\u00f3 \u00edt nh\u1ea5t 4 k\u00fd t\u1ef1';
                return;
            }
            if (this.newPassword !== this.confirmPassword) {
                this.changePasswordError = 'M\u1eadt kh\u1ea9u x\u00e1c nh\u1eadn kh\u00f4ng kh\u1edbp';
                return;
            }

            this.changePasswordLoading = true;
            try {
                const data = await api('/api/auth/change-password', 'POST', {
                    old_password: this.oldPassword,
                    new_password: this.newPassword,
                });
                this.toast(data.message || '\u0110\u00e3 \u0111\u1ed5i m\u1eadt kh\u1ea9u!', 'success');
                this.showChangePassword = false;
                this.mustChangePassword = false;
                this.oldPassword = '';
                this.newPassword = '';
                this.confirmPassword = '';
            } catch (e) {
                this.changePasswordError = e.message || '\u0110\u1ed5i m\u1eadt kh\u1ea9u th\u1ea5t b\u1ea1i';
            } finally {
                this.changePasswordLoading = false;
            }
        },

        async logout() {
            try {
                await fetch(`${API}/api/auth/logout`, {
                    method: 'POST',
                    credentials: 'same-origin',
                });
            } catch { /* ignore */ }
            this.stopChatStream();
            this.authenticated = false;
            if (this._eventSource) {
                this._eventSource.close();
                this._eventSource = null;
            }
            this._stopPolling();
            this.sseConnected = false;
            this.connected = false;
            this.bots = [];
            this.schedules = [];
            this.logs = [];
            this.chatMessages = [];
            this.chatSessionId = '';
            localStorage.removeItem('kaka-dashboard-chat-session');
        },

        // ── Health ──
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

        // ── SSE (Server-Sent Events) ──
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

            es.addEventListener('bot-status', (e) => {
                const data = JSON.parse(e.data);
                this._handleBotEvent(data);
            });

            es.addEventListener('schedule-update', (e) => {
                const data = JSON.parse(e.data);
                this._handleScheduleEvent(data);
            });

            es.addEventListener('config-change', (e) => {
                const data = JSON.parse(e.data);
                this.addLog(`Config changed: ${data.key}`, 'info');
                this.toast(`Config updated: ${data.key}`, 'info');
            });

            es.addEventListener('audit', (e) => {
                const data = JSON.parse(e.data);
                const action = data.action || 'unknown';
                const detail = data.username ? ` (${data.username})` : '';
                this.addLog(`Audit: ${action}${detail}`, 'warning');
                // Reload channels if pairing event
                if (action === 'user_paired' || action === 'user_unpaired') {
                    this.loadChannels();
                    // Ẩn mã pair khi đã pair thành công
                    if (action === 'user_paired' && data.channel) {
                        this.channels[data.channel].activeCode = null;
                        this.channels[data.channel].countdown = 0;
                        this.toast(`${data.username || data.chat_id} đã pair ${data.channel}!`, 'success');
                    }
                }
            });

            es.onerror = () => {
                this.sseConnected = false;
                // Auto-reconnect is built into EventSource
                // But add polling fallback
                if (!this._pollingInterval) {
                    this._startPolling();
                }
            };

            es.onopen = () => {
                this.sseConnected = true;
                // Stop polling fallback if SSE recovers
                this._stopPolling();
            };
        },

        _handleBotEvent(data) {
            const idx = this.bots.findIndex(b => b.name === data.name);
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
            this.loadSchedules(); // Reload full list
            const msg = `Schedule ${data.action}: ${data.description || data.job_id}`;
            this.addLog(msg, 'info');
            this.toast(msg, 'info');
        },

        // ── Polling Fallback ──
        _pollingInterval: null,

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

        // ── Bot Management ──
        async loadBots() {
            try {
                const res = await api('/api/bots');
                this.bots = res.bots || [];
            } catch { /* ignore */ }
        },

        async startBot(name) {
            try {
                const res = await api(`/api/bots/${name}/start`, 'POST');
                this.toast(res.message, res.status === 'running' ? 'success' : 'error');
                await this.loadBots();
            } catch (e) {
                this.toast(`Failed to start ${name}: ${e.message}`, 'error');
            }
        },

        async stopBot(name) {
            try {
                const res = await api(`/api/bots/${name}/stop`, 'POST');
                this.toast(res.message, 'success');
                await this.loadBots();
            } catch (e) {
                this.toast(`Failed to stop ${name}: ${e.message}`, 'error');
            }
        },

        async restartBot(name) {
            try {
                const res = await api(`/api/bots/${name}/restart`, 'POST');
                this.toast(res.message, 'info');
                await this.loadBots();
            } catch (e) {
                this.toast(`Failed to restart ${name}: ${e.message}`, 'error');
            }
        },

        async toggleBotEnabled(name, enabled) {
            try {
                await api('/api/config', 'POST', { key: `bots.${name}.enabled`, value: enabled });
                this.toast(`${name} ${enabled ? 'enabled' : 'disabled'}`, 'success');
                if (name === 'telegram') this.configForm.telegramEnabled = enabled;
                if (name === 'discord') this.configForm.discordEnabled = enabled;
                await this.loadBots();
            } catch (e) {
                this.toast(`Failed to toggle ${name}: ${e.message}`, 'error');
            }
        },

        // ── Schedule Management ──
        async loadSchedules() {
            try {
                const res = await api('/api/schedules');
                this.schedules = res.schedules || [];
            } catch { /* ignore */ }
        },

        async createSchedule() {
            const f = this.scheduleForm;

            if (!f.chat_id) {
                this.toast('Vui l\u00f2ng ch\u1ecdn user nh\u1eadn k\u1ebft qu\u1ea3 (Chat ID)', 'error');
                return;
            }

            let params = {};

            if (f.schedule_type === 'cron') {
                params = {};
                if (f.cron_hour !== null && f.cron_hour !== '') params.hour = parseInt(f.cron_hour);
                if (f.cron_minute !== null && f.cron_minute !== '') params.minute = parseInt(f.cron_minute);
                if (f.cron_day_of_week && f.cron_day_of_week !== '*') params.day_of_week = f.cron_day_of_week;
            } else if (f.schedule_type === 'interval') {
                if (f.interval_hours) params.hours = parseInt(f.interval_hours);
                if (f.interval_minutes) params.minutes = parseInt(f.interval_minutes);
                if (!params.hours && !params.minutes) params.minutes = 30;
            } else if (f.schedule_type === 'once') {
                params.delay_minutes = parseInt(f.delay_minutes) || 5;
            }

            try {
                const res = await api('/api/schedules', 'POST', {
                    task: f.task,
                    schedule_type: f.schedule_type,
                    schedule_params: params,
                    interface_type: f.interface_type,
                    chat_id: f.chat_id,
                    description: f.description,
                    user_id: f.user_id || 'dashboard',
                });
                this.toast(`Schedule created: ${res.job_id}`, 'success');
                this.showScheduleForm = false;
                this.resetScheduleForm();
                await this.loadSchedules();
            } catch (e) {
                this.toast(`Failed to create schedule: ${e.message}`, 'error');
            }
        },

        async toggleSchedule(jobId) {
            try {
                const res = await api(`/api/schedules/${jobId}`, 'PATCH');
                const action = res.is_active ? 'resumed' : 'paused';
                this.toast(`Schedule ${action}: ${jobId}`, 'info');
                await this.loadSchedules();
            } catch (e) {
                this.toast(`Toggle failed: ${e.message}`, 'error');
            }
        },

        async deleteSchedule(jobId) {
            if (!confirm(`Delete schedule ${jobId}?`)) return;
            try {
                await api(`/api/schedules/${jobId}`, 'DELETE');
                this.toast(`Schedule deleted: ${jobId}`, 'success');
                await this.loadSchedules();
            } catch (e) {
                this.toast(`Delete failed: ${e.message}`, 'error');
            }
        },

        resetScheduleForm() {
            this.scheduleForm = {
                task: '',
                schedule_type: 'cron',
                interface_type: 'telegram',
                chat_id: '',
                description: '',
                user_id: 'dashboard',
                cron_hour: null,
                cron_minute: 0,
                cron_day_of_week: '*',
                interval_hours: 0,
                interval_minutes: 30,
                delay_minutes: 5,
            };
        },

        // ── Config ──
        async loadConfig() {
            try {
                const config = await api('/api/config');

                const model = config?.agent?.default_model;
                if (model) this.configForm.defaultModel = model;

                if (config?.agent?.working_dir) this.configForm.workingDir = config.agent.working_dir;
                if (config?.agent?.recursion_limit != null) this.configForm.recursionLimit = config.agent.recursion_limit;

                const telegramToken = config?.bots?.telegram?.token;
                if (telegramToken) this.configForm.telegramToken = telegramToken;
                this.configForm.telegramEnabled = config?.bots?.telegram?.enabled === true;

                const tgTrim = config?.bots?.telegram?.trim;
                if (tgTrim) {
                    this.configForm.telegramTrimEnabled = tgTrim.enabled !== false;
                    if (tgTrim.max_tokens != null) this.configForm.telegramTrimMaxTokens = tgTrim.max_tokens;
                    if (tgTrim.strategy) this.configForm.telegramTrimStrategy = tgTrim.strategy;
                }

                const discordToken = config?.bots?.discord?.token;
                if (discordToken) this.configForm.discordToken = discordToken;
                this.configForm.discordEnabled = config?.bots?.discord?.enabled === true;

                const dcTrim = config?.bots?.discord?.trim;
                if (dcTrim) {
                    this.configForm.discordTrimEnabled = dcTrim.enabled !== false;
                    if (dcTrim.max_tokens != null) this.configForm.discordTrimMaxTokens = dcTrim.max_tokens;
                    if (dcTrim.strategy) this.configForm.discordTrimStrategy = dcTrim.strategy;
                }

                if (config?.dashboard?.host) this.configForm.dashboardHost = config.dashboard.host;
                if (config?.dashboard?.port != null) this.configForm.dashboardPort = config.dashboard.port;
                this.configForm.acpEnabled = config?.acp?.enabled !== false;
                if (config?.scheduler?.timezone) this.configForm.schedulerTimezone = config.scheduler.timezone;
                if (config?.scheduler?.max_jobs_per_user != null) this.configForm.schedulerMaxJobs = config.scheduler.max_jobs_per_user;
            } catch { /* ignore */ }
        },

        async loadModelOptions() {
            try {
                const optionsRes = await api('/api/config/models/options');

                const options = optionsRes?.options || [];
                this.modelOptions = options
                    .map(item => ({
                        value: item?.value || '',
                        name: item?.name || item?.model || item?.value || '',
                    }))
                    .filter(item => item.value);

                if (!this.configForm.defaultModel && this.modelOptions.length > 0) {
                    this.configForm.defaultModel = this.modelOptions[0].value;
                }
            } catch {
                this.modelOptions = [];
            }
        },

        async saveConfigKey(key, value) {
            if (!value) {
                this.toast(`Empty value for ${key}`, 'error');
                return;
            }
            try {
                await api('/api/config', 'POST', { key, value });
                this.toast(`Config saved: ${key}`, 'success');
                this.addLog(`Config saved: ${key}`, 'success');
            } catch (e) {
                this.toast(`Failed to save: ${e.message}`, 'error');
            }
        },

        // ── Providers ──
        normalizeProviderModels(provider) {
            const models = Array.isArray(provider?.models) ? provider.models : [];
            return models
                .map(item => String(item || '').trim())
                .filter(Boolean);
        },

        providerModelsPreview(provider) {
            return this.normalizeProviderModels(provider).join(', ');
        },

        parseProviderModels(text) {
            const parts = String(text || '')
                .split(/[\n,]/g)
                .map(item => item.trim())
                .filter(Boolean);

            const unique = [];
            const seen = new Set();
            for (const model of parts) {
                if (seen.has(model)) continue;
                seen.add(model);
                unique.push(model);
            }
            return unique;
        },

        resetProviderForm() {
            this.editingProviderId = '';
            this.providerForm = {
                type: 'builtin',
                builtinKey: '',
                providerId: '',
                displayName: '',
                baseUrl: '',
                apiKey: '',
                modelsText: '',
                enabled: true,
            };
        },

        async loadProviders() {
            this.providersLoading = true;
            try {
                const [providersRes, builtinRes] = await Promise.all([
                    api('/api/providers'),
                    api('/api/providers/builtin'),
                ]);

                this.providers = Array.isArray(providersRes?.providers)
                    ? providersRes.providers
                    : [];
                this.builtinProviders = Array.isArray(builtinRes?.providers)
                    ? builtinRes.providers
                    : [];
            } catch (e) {
                this.providers = [];
                this.builtinProviders = [];
                this.toast(`Không tải được providers: ${e.message}`, 'error');
            } finally {
                this.providersLoading = false;
            }
        },

        startEditProvider(provider) {
            this.editingProviderId = provider.provider_id || '';
            this.providerForm = {
                type: provider.type || 'builtin',
                builtinKey: provider.builtin_key || provider.provider_id || '',
                providerId: provider.provider_id || '',
                displayName: provider.display_name || provider.provider_id || '',
                baseUrl: provider.base_url || '',
                apiKey: '',
                modelsText: this.normalizeProviderModels(provider).join(', '),
                enabled: provider.enabled !== false,
            };
            this.page = 'providers';
        },

        cancelEditProvider() {
            this.resetProviderForm();
        },

        async deleteProvider(providerId) {
            if (!providerId) return;
            if (!confirm(`Xóa provider ${providerId}?`)) return;

            try {
                await api(`/api/providers/${encodeURIComponent(providerId)}`, 'DELETE');
                this.toast(`Đã xóa provider: ${providerId}`, 'success');
                await this.loadProviders();
                await this.loadModelOptions();
            } catch (e) {
                this.toast(`Không xóa được provider: ${e.message}`, 'error');
            }
        },

        async fetchOpenAICompatibleModels() {
            const baseUrl = String(this.providerForm.baseUrl || '').trim();
            const apiKey = String(this.providerForm.apiKey || '').trim();

            if (!baseUrl) {
                this.toast('Bạn cần nhập base URL trước', 'error');
                return;
            }

            try {
                const res = await api('/api/providers/openai-compatible/models', 'POST', {
                    base_url: baseUrl,
                    api_key: apiKey || null,
                });
                const models = Array.isArray(res?.models) ? res.models : [];
                if (models.length === 0) {
                    this.toast('Không lấy được model nào, hãy nhập tay', 'info');
                    return;
                }
                this.providerForm.modelsText = models.join(', ');
                this.toast(`Đã lấy ${models.length} models`, 'success');
            } catch (e) {
                this.toast(`Không lấy được models tự động: ${e.message}`, 'error');
            }
        },

        async saveProvider() {
            const type = String(this.providerForm.type || '').trim();
            const isEditing = Boolean(this.editingProviderId);
            const models = this.parseProviderModels(this.providerForm.modelsText);
            const enabledValue = this.providerForm.enabled === true || this.providerForm.enabled === 'true';

            if (type === 'builtin') {
                if (!this.providerForm.builtinKey) {
                    this.toast('Chọn built-in provider trước khi lưu', 'error');
                    return;
                }

                if (!isEditing && !String(this.providerForm.apiKey || '').trim()) {
                    this.toast('Built-in provider cần API key khi tạo mới', 'error');
                    return;
                }

                const payload = {
                    type: 'builtin',
                    builtin_key: this.providerForm.builtinKey,
                    display_name: this.providerForm.displayName || null,
                    api_key: this.providerForm.apiKey || null,
                    models,
                    enabled: enabledValue,
                };

                try {
                    if (isEditing) {
                        await api(`/api/providers/${encodeURIComponent(this.editingProviderId)}`, 'PUT', {
                            display_name: payload.display_name,
                            api_key: payload.api_key,
                            enabled: payload.enabled,
                        });
                        this.toast(`Đã cập nhật provider ${this.editingProviderId}`, 'success');
                    } else {
                        await api('/api/providers', 'POST', payload);
                        this.toast(`Đã thêm provider ${this.providerForm.builtinKey}`, 'success');
                    }

                    await this.loadProviders();
                    await this.loadModelOptions();
                    this.resetProviderForm();
                } catch (e) {
                    this.toast(`Không lưu được provider: ${e.message}`, 'error');
                }
                return;
            }

            if (type !== 'openai_compatible') {
                this.toast('Loại provider không hợp lệ', 'error');
                return;
            }

            if (!isEditing && !String(this.providerForm.providerId || '').trim()) {
                this.toast('Bạn cần nhập provider ID', 'error');
                return;
            }
            if (!String(this.providerForm.baseUrl || '').trim()) {
                this.toast('Bạn cần nhập base URL', 'error');
                return;
            }
            if (models.length === 0) {
                this.toast('Bạn cần ít nhất 1 model', 'error');
                return;
            }
            if (!isEditing && !String(this.providerForm.apiKey || '').trim()) {
                this.toast('OpenAI-compatible provider cần API key khi tạo mới', 'error');
                return;
            }

            const payload = {
                type: 'openai_compatible',
                provider_id: this.providerForm.providerId,
                display_name: this.providerForm.displayName || null,
                base_url: this.providerForm.baseUrl,
                api_key: this.providerForm.apiKey || null,
                models,
                enabled: enabledValue,
            };

            try {
                if (isEditing) {
                    await api(`/api/providers/${encodeURIComponent(this.editingProviderId)}`, 'PUT', {
                        display_name: payload.display_name,
                        base_url: payload.base_url,
                        api_key: payload.api_key,
                        models: payload.models,
                        enabled: payload.enabled,
                    });
                    this.toast(`Đã cập nhật provider ${this.editingProviderId}`, 'success');
                } else {
                    await api('/api/providers', 'POST', payload);
                    this.toast(`Đã thêm provider ${payload.provider_id}`, 'success');
                }

                await this.loadProviders();
                await this.loadModelOptions();
                this.resetProviderForm();
            } catch (e) {
                this.toast(`Không lưu được provider: ${e.message}`, 'error');
            }
        },

        // ── Chat ──
        async ensureChatSession() {
            try {
                const res = await api('/api/chat/sessions', 'POST');
                this.chatSessionId = res.session_id || '';
                if (this.chatSessionId) {
                    localStorage.setItem('kaka-dashboard-chat-session', this.chatSessionId);
                    await this.loadChatHistory();
                }
            } catch (e) {
                this.chatError = e.message || 'Kh\u00f4ng t\u1ea1o \u0111\u01b0\u1ee3c chat session';
            }
        },

        async openChatPage() {
            this.page = 'chat';
            if (!this.chatSessionId) {
                await this.ensureChatSession();
            } else if (this.chatMessages.length === 0) {
                await this.loadChatHistory();
            }
        },

        async loadChatHistory() {
            if (!this.chatSessionId) return;
            try {
                const res = await api(`/api/chat/sessions/${this.chatSessionId}/history`);
                this.chatMessages = this._groupToolMessages(res.messages || []);
            } catch (e) {
                this.chatError = e.message || 'Kh\u00f4ng t\u1ea3i \u0111\u01b0\u1ee3c l\u1ecbch s\u1eed chat';
            }
        },

        _normalizeChatMessage(item) {
            const type = item?.type || 'system';
            return {
                id: `${type}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
                type,
                text: item?.text || '',
                tool_calls: item?.tool_calls || [],
                tool_result: item?.tool_result || null,
                items: item?.items || [],
                expanded: item?.expanded === true,
            };
        },

        _groupToolMessages(messages) {
            const grouped = [];

            for (const raw of messages || []) {
                const msg = this._normalizeChatMessage(raw);
                if (msg.type === 'tool_call' || msg.type === 'tool_result') {
                    const toolItem = {
                        id: msg.id,
                        type: msg.type,
                        text: msg.text,
                        tool_calls: msg.tool_calls || [],
                        tool_result: msg.tool_result || null,
                    };
                    const last = grouped[grouped.length - 1];
                    if (last && last.type === 'tool_group') {
                        last.items.push(toolItem);
                        last.text = `Tool Usage (${last.items.length})`;
                    } else {
                        grouped.push(this._normalizeChatMessage({
                            type: 'tool_group',
                            text: 'Tool Usage (1)',
                            items: [toolItem],
                            expanded: false,
                        }));
                    }
                    continue;
                }
                grouped.push(msg);
            }

            return grouped;
        },

        _appendToolEvent(message) {
            const toolItem = {
                id: `${message.type}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
                type: message.type,
                text: message.text || '',
                tool_calls: message.tool_calls || [],
                tool_result: message.tool_result || null,
            };
            const last = this.chatMessages[this.chatMessages.length - 1];
            if (last && last.type === 'tool_group') {
                last.items.push(toolItem);
                last.text = `Tool Usage (${last.items.length})`;
                return last;
            }
            return this._pushChatMessage({
                type: 'tool_group',
                text: 'Tool Usage (1)',
                items: [toolItem],
                expanded: false,
            });
        },

        toggleToolGroup(messageId) {
            const message = this.chatMessages.find(item => item.id === messageId);
            if (message) {
                message.expanded = !message.expanded;
            }
        },

        _pushChatMessage(message) {
            const normalized = this._normalizeChatMessage(message);
            this.chatMessages.push(normalized);
            this.$nextTick(() => {
                const container = document.getElementById('chatMessages');
                if (container) {
                    container.scrollTop = container.scrollHeight;
                }
            });
            return normalized;
        },

        stopChatStream() {
            if (this.chatController) {
                this.chatController.abort();
                this.chatController = null;
            }
            this.chatLoading = false;
        },

        handleChatInputKeydown(event) {
            if (event.key !== 'Enter') return;
            if (event.shiftKey || event.isComposing) return;

            const text = (this.chatInput || '').trim();
            if (!text || this.chatLoading) {
                event.preventDefault();
                return;
            }

            event.preventDefault();
            this.sendChatMessage();
        },

        resizeChatInput(element) {
            if (!element) return;
            element.style.height = 'auto';
            element.style.height = `${Math.min(element.scrollHeight, 180)}px`;
        },

        resetChatInputHeight() {
            this.$nextTick(() => {
                if (!this.$refs.chatInput) return;
                this.$refs.chatInput.style.height = '';
            });
        },

        async clearChatHistory() {
            if (!this.chatSessionId) return;
            if (!confirm('X\u00f3a to\u00e0n b\u1ed9 l\u1ecbch s\u1eed chat hi\u1ec7n t\u1ea1i?')) return;
            try {
                this.stopChatStream();
                const res = await api(`/api/chat/sessions/${this.chatSessionId}`, 'DELETE');
                if (!res || res.ok !== true) {
                    throw new Error('Kh\u00f4ng x\u00f3a \u0111\u01b0\u1ee3c l\u1ecbch s\u1eed chat');
                }
                this.chatMessages = [];
                this.chatError = '';
                this.toast('\u0110\u00e3 x\u00f3a l\u1ecbch s\u1eed chat', 'success');
            } catch (e) {
                this.toast(`X\u00f3a chat th\u1ea5t b\u1ea1i: ${e.message}`, 'error');
            }
        },

        async sendChatMessage() {
            const text = (this.chatInput || '').trim();
            if (!text || this.chatLoading) return;

            if (!this.chatSessionId) {
                await this.ensureChatSession();
                if (!this.chatSessionId) return;
            }

            this.chatError = '';
            this.chatLoading = true;
            this._pushChatMessage({ type: 'user', text });
            this.chatInput = '';
            this.resetChatInputHeight();

            let assistantMessage = null;
            const controller = new AbortController();
            this.chatController = controller;

            try {
                const res = await fetch(`${API}/api/chat/sessions/${this.chatSessionId}/messages`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    credentials: 'same-origin',
                    body: JSON.stringify({ text }),
                    signal: controller.signal,
                });

                if (res.status === 401) {
                    window.dispatchEvent(new CustomEvent('auth-expired'));
                    throw new Error('Session expired');
                }
                if (!res.ok || !res.body) {
                    const err = await res.json().catch(() => ({ detail: res.statusText }));
                    throw new Error(err.detail || 'Chat request failed');
                }

                const reader = res.body.getReader();
                const decoder = new TextDecoder();
                let buffer = '';

                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;

                    buffer += decoder.decode(value, { stream: true });
                    const events = buffer.split('\n\n');
                    buffer = events.pop() || '';

                    for (const rawEvent of events) {
                        const line = rawEvent
                            .split('\n')
                            .find(item => item.startsWith('data: '));
                        if (!line) continue;

                        const payload = JSON.parse(line.slice(6));

                        if (payload.event_type === 'assistant_delta' || payload.event_type === 'final') {
                            if (!assistantMessage) {
                                assistantMessage = this._pushChatMessage({ type: 'assistant', text: '' });
                            }
                            assistantMessage.text += payload.text || '';
                        } else if (payload.event_type === 'tool_call') {
                            this._appendToolEvent({
                                type: 'tool_call',
                                text: payload.text || '[tool_call]',
                                tool_calls: payload.tool_calls || [],
                            });
                        } else if (payload.event_type === 'tool_result') {
                            this._appendToolEvent({
                                type: 'tool_result',
                                text: payload.text || '[tool_result]',
                                tool_result: payload.tool_result || null,
                            });
                        } else if (payload.event_type === 'error') {
                            this.chatError = payload.text || 'Chat stream error';
                            this._pushChatMessage({ type: 'system', text: this.chatError });
                        } else if (payload.event_type === 'done') {
                            this.chatLoading = false;
                        }
                    }
                }
            } catch (e) {
                if (e.name !== 'AbortError') {
                    this.chatError = e.message || 'Chat failed';
                    this.toast(`Chat l\u1ed7i: ${this.chatError}`, 'error');
                }
            } finally {
                this.chatLoading = false;
                this.chatController = null;
            }
        },

        chatMessageClass(type) {
            return {
                user: 'chat-message user',
                assistant: 'chat-message assistant',
                tool_group: 'chat-message tool-group',
                system: 'chat-message system',
            }[type] || 'chat-message system';
        },

        formatToolResult(output) {
            if (output === null || output === undefined) return '';
            if (typeof output === 'string') return output;
            try {
                return JSON.stringify(output, null, 2);
            } catch {
                return String(output);
            }
        },

        // ── Toasts ──
        toast(message, type = 'info') {
            const id = ++this._toastId;
            this.toasts.push({ id, message, type, visible: true });
            setTimeout(() => this.removeToast(id), 4000);
        },

        removeToast(id) {
            const idx = this.toasts.findIndex(t => t.id === id);
            if (idx !== -1) {
                this.toasts[idx].visible = false;
                setTimeout(() => {
                    this.toasts = this.toasts.filter(t => t.id !== id);
                }, 300);
            }
        },

        // ── Logs ──
        addLog(message, type = 'info') {
            const time = new Date().toLocaleTimeString();
            this.logs.unshift({ time: `[${time}]`, message, type });
            if (this.logs.length > 200) this.logs.splice(200);
        },

        // ── Formatters ──
        formatUptime(startedAt) {
            if (!startedAt) return '-';
            const started = new Date(startedAt);
            const seconds = Math.floor((Date.now() - started) / 1000);
            if (seconds < 60) return `${seconds}s`;
            if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
            const h = Math.floor(seconds / 3600);
            const m = Math.floor((seconds % 3600) / 60);
            return `${h}h ${m}m`;
        },

        formatCountdown(seconds) {
            if (!seconds || seconds <= 0) return '0:00';
            const m = Math.floor(seconds / 60);
            const s = seconds % 60;
            return `${m}:${String(s).padStart(2, '0')}`;
        },

        formatScheduleParams(s) {
            const p = s.schedule_params;
            if (s.schedule_type === 'cron') {
                const parts = [];
                if (p.hour !== undefined) parts.push(`${String(p.hour).padStart(2, '0')}:${String(p.minute || 0).padStart(2, '0')}`);
                if (p.day_of_week) parts.push(p.day_of_week);
                return parts.join(' ') || JSON.stringify(p);
            }
            if (s.schedule_type === 'interval') {
                const parts = [];
                if (p.hours) parts.push(`${p.hours}h`);
                if (p.minutes) parts.push(`${p.minutes}m`);
                return `every ${parts.join(' ')}`;
            }
            if (s.schedule_type === 'once') {
                return `delay ${p.delay_minutes || 0}m`;
            }
            return JSON.stringify(p);
        },

        formatDate(iso) {
            if (!iso) return '-';
            try {
                const d = new Date(iso);
                return d.toLocaleDateString('vi-VN') + ' ' + d.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
            } catch {
                return iso;
            }
        },

        // ── Channel Pairing ──
        async loadChannels() {
            try {
                const [tg, dc] = await Promise.all([
                    api('/api/pairing/telegram/users'),
                    api('/api/pairing/discord/users'),
                ]);
                this.channels.telegram.users = tg.users || [];
                this.channels.discord.users = dc.users || [];
            } catch { /* ignore on 401 etc */ }
        },

        async generatePairCode(channel) {
            try {
                const res = await api(`/api/pairing/${channel}/generate`, 'POST');
                this.channels[channel].activeCode = { code: res.code };
                this.channels[channel].countdown = res.expires_in;
                this.toast(`M\u00e3 pair ${channel}: ${res.code}`, 'success');

                // Start countdown
                this._startCountdown(channel, res.expires_in);
            } catch (e) {
                this.toast(`L\u1ed7i t\u1ea1o m\u00e3 pair: ${e.message}`, 'error');
            }
        },

        _startCountdown(channel, seconds) {
            // Clear existing countdown for this channel
            if (this._countdownIntervals[channel]) {
                clearInterval(this._countdownIntervals[channel]);
            }

            this.channels[channel].countdown = seconds;

            this._countdownIntervals[channel] = setInterval(() => {
                this.channels[channel].countdown--;
                if (this.channels[channel].countdown <= 0) {
                    clearInterval(this._countdownIntervals[channel]);
                    this._countdownIntervals[channel] = null;
                    this.channels[channel].activeCode = null;
                    this.channels[channel].countdown = 0;
                }
            }, 1000);
        },

        async unpairUser(channel, chatId) {
            if (!confirm(`Unpair user ${chatId} t\u1eeb ${channel}?`)) return;
            try {
                await api(`/api/pairing/${channel}/${chatId}`, 'DELETE');
                this.toast(`\u0110\u00e3 unpair user ${chatId}`, 'success');
                await this.loadChannels();
            } catch (e) {
                this.toast(`Unpair th\u1ea5t b\u1ea1i: ${e.message}`, 'error');
            }
        },
    };
}
