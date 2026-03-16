/**
 * Kaka-Agent Dashboard — Alpine.js facade
 */

(function () {
    const ns = window.KakaDashboard || {};
    const { defineComputed, formatUptime, formatCountdown, formatScheduleParams, formatDate } = ns.utils;

    function createUiHelpers() {
        return {
            toast(message, type = 'info') {
                const id = ++this._toastId;
                this.toasts.push({ id, message, type, visible: true });
                setTimeout(() => this.removeToast(id), 4000);
            },

            removeToast(id) {
                const idx = this.toasts.findIndex((toast) => toast.id === id);
                if (idx !== -1) {
                    this.toasts[idx].visible = false;
                    setTimeout(() => {
                        this.toasts = this.toasts.filter((toast) => toast.id !== id);
                    }, 300);
                }
            },

            addLog(message, type = 'info') {
                const time = new Date().toLocaleTimeString();
                this.logs.unshift({ time: `[${time}]`, message, type });
                if (this.logs.length > 200) {
                    this.logs.splice(200);
                }
            },

            formatUptime(startedAt) {
                return formatUptime(startedAt);
            },

            formatCountdown(seconds) {
                return formatCountdown(seconds);
            },

            formatScheduleParams(schedule) {
                return formatScheduleParams(schedule);
            },

            formatDate(iso) {
                return formatDate(iso);
            },
        };
    }

    function dashboard() {
        const instance = {
            ...ns.createDashboardState(),
            ...createUiHelpers(),
            ...ns.createAuthFeature(),
            ...ns.createRuntimeFeature(),
            ...ns.createBotsSchedulesFeature(),
            ...ns.createConfigProvidersFeature(),
            ...ns.createChatFeature(),
            ...ns.createChannelsFeature(),
        };

        return defineComputed(instance, {
            filteredBots: {
                get() {
                    if (this.botFilter === 'all') return this.bots;
                    if (this.botFilter === 'running') return this.bots.filter((bot) => bot.status === 'running');
                    return this.bots.filter((bot) => bot.status !== 'running');
                },
            },
            filteredLogs: {
                get() {
                    if (this.logFilter === 'all') return this.logs;
                    return this.logs.filter((log) => log.type === this.logFilter);
                },
            },
        });
    }

    window.dashboard = dashboard;
})();
