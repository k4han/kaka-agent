window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    const { api } = ns.services;
    const { parseProviderModels, normalizeProviderModels } = ns.utils;

    function createConfigProvidersFeature() {
        return {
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
                } catch {
                    // ignore
                }
            },

            async loadModelOptions() {
                try {
                    const optionsRes = await api('/api/config/models/options');
                    const options = optionsRes?.options || [];
                    this.modelOptions = options
                        .map((item) => ({
                            value: item?.value || '',
                            name: item?.name || item?.model || item?.value || '',
                        }))
                        .filter((item) => item.value);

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
                } catch (error) {
                    this.toast(`Failed to save: ${error.message}`, 'error');
                }
            },

            async saveConfig() {
                const form = this.configForm;
                const updates = [
                    { key: 'bots.telegram.enabled', value: form.telegramEnabled },
                    { key: 'bots.telegram.trim.enabled', value: form.telegramTrimEnabled },
                    { key: 'bots.telegram.trim.max_tokens', value: form.telegramTrimMaxTokens },
                    { key: 'bots.discord.enabled', value: form.discordEnabled },
                    { key: 'bots.discord.trim.enabled', value: form.discordTrimEnabled },
                    { key: 'bots.discord.trim.max_tokens', value: form.discordTrimMaxTokens },
                    { key: 'agent.default_model', value: form.defaultModel },
                    { key: 'agent.working_dir', value: form.workingDir },
                    { key: 'agent.recursion_limit', value: form.recursionLimit },
                    { key: 'dashboard.host', value: form.dashboardHost },
                    { key: 'dashboard.port', value: form.dashboardPort },
                    { key: 'acp.enabled', value: form.acpEnabled },
                    { key: 'scheduler.timezone', value: form.schedulerTimezone },
                    { key: 'scheduler.max_jobs_per_user', value: form.schedulerMaxJobs },
                ].filter(({ value }) => value !== '' && value !== null && value !== undefined);

                for (const [key, value] of [
                    ['bots.telegram.token', form.telegramToken],
                    ['bots.discord.token', form.discordToken],
                ]) {
                    if (String(value || '').trim()) {
                        updates.push({ key, value: String(value).trim() });
                    }
                }

                if (updates.length === 0) {
                    this.toast('Không có thay đổi để lưu', 'info');
                    return;
                }

                try {
                    const res = await api('/api/config/batch', 'POST', { updates });
                    this.toast(`Đã lưu ${res.saved} cài đặt`, 'success');
                    this.addLog(`Config saved (${res.saved} keys)`, 'success');
                } catch (error) {
                    this.toast(`Lưu config thất bại: ${error.message}`, 'error');
                }
            },

            normalizeProviderModels(provider) {
                return normalizeProviderModels(provider);
            },

            providerModelsPreview(provider) {
                return normalizeProviderModels(provider).join(', ');
            },

            parseProviderModels(text) {
                return parseProviderModels(text);
            },

            resetProviderForm() {
                this.editingProviderId = '';
                this.showProviderForm = false;
                this.providerTestResult = null;
                this.providerTesting = false;
                this.providerForm = ns.createProviderForm();
            },

            async loadProviders() {
                this.providersLoading = true;
                try {
                    const [providersRes, builtinRes] = await Promise.all([
                        api('/api/providers'),
                        api('/api/providers/builtin'),
                    ]);
                    this.providers = Array.isArray(providersRes?.providers) ? providersRes.providers : [];
                    this.builtinProviders = Array.isArray(builtinRes?.providers) ? builtinRes.providers : [];
                } catch (error) {
                    this.providers = [];
                    this.builtinProviders = [];
                    this.toast(`Không tải được providers: ${error.message}`, 'error');
                } finally {
                    this.providersLoading = false;
                }
            },

            startEditProvider(provider) {
                this.editingProviderId = provider.provider_id || '';
                this.showProviderForm = true;
                this.providerForm = {
                    type: provider.type || 'builtin',
                    builtinKey: provider.builtin_key || provider.provider_id || '',
                    providerId: provider.provider_id || '',
                    displayName: provider.display_name || provider.provider_id || '',
                    baseUrl: provider.base_url || '',
                    apiKey: '',
                    modelsText: normalizeProviderModels(provider).join(', '),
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
                } catch (error) {
                    this.toast(`Không xóa được provider: ${error.message}`, 'error');
                }
            },

            async testProvider() {
                const baseUrl = String(this.providerForm.baseUrl || '').trim();
                if (!baseUrl) {
                    this.toast('Nhập base URL trước', 'error');
                    return;
                }
                this.providerTesting = true;
                this.providerTestResult = null;
                try {
                    const res = await api('/api/providers/openai-compatible/test', 'POST', {
                        base_url: baseUrl,
                        api_key: this.providerForm.apiKey || null,
                    });
                    this.providerTestResult = { ok: res.ok, message: res.message };
                } catch (error) {
                    this.providerTestResult = { ok: false, message: error.message || 'Test thất bại' };
                } finally {
                    this.providerTesting = false;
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
                } catch (error) {
                    this.toast(`Không lấy được models tự động: ${error.message}`, 'error');
                }
            },

            async saveProvider() {
                const type = String(this.providerForm.type || '').trim();
                const isEditing = Boolean(this.editingProviderId);
                const models = parseProviderModels(this.providerForm.modelsText);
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
                    } catch (error) {
                        this.toast(`Không lưu được provider: ${error.message}`, 'error');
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
                } catch (error) {
                    this.toast(`Không lưu được provider: ${error.message}`, 'error');
                }
            },
        };
    }

    ns.createConfigProvidersFeature = createConfigProvidersFeature;
})(window.KakaDashboard);
