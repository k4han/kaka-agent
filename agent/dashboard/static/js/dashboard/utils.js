window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    function defineComputed(target, descriptors) {
        return Object.defineProperties(target, descriptors);
    }

    function formatUptime(startedAt) {
        if (!startedAt) return '-';
        const started = new Date(startedAt);
        const seconds = Math.floor((Date.now() - started) / 1000);
        if (seconds < 60) return `${seconds}s`;
        if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
        const hours = Math.floor(seconds / 3600);
        const minutes = Math.floor((seconds % 3600) / 60);
        return `${hours}h ${minutes}m`;
    }

    function formatCountdown(seconds) {
        if (!seconds || seconds <= 0) return '0:00';
        const minutes = Math.floor(seconds / 60);
        const remainder = seconds % 60;
        return `${minutes}:${String(remainder).padStart(2, '0')}`;
    }

    function formatScheduleParams(schedule) {
        const params = schedule.schedule_params;
        if (schedule.schedule_type === 'cron') {
            const parts = [];
            if (params.hour !== undefined) {
                parts.push(`${String(params.hour).padStart(2, '0')}:${String(params.minute || 0).padStart(2, '0')}`);
            }
            if (params.day_of_week) {
                parts.push(params.day_of_week);
            }
            return parts.join(' ') || JSON.stringify(params);
        }
        if (schedule.schedule_type === 'interval') {
            const parts = [];
            if (params.hours) parts.push(`${params.hours}h`);
            if (params.minutes) parts.push(`${params.minutes}m`);
            return `every ${parts.join(' ')}`;
        }
        if (schedule.schedule_type === 'once') {
            return `delay ${params.delay_minutes || 0}m`;
        }
        return JSON.stringify(params);
    }

    function formatDate(iso) {
        if (!iso) return '-';
        try {
            const date = new Date(iso);
            return date.toLocaleDateString('vi-VN') + ' ' + date.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
        } catch {
            return iso;
        }
    }

    function formatToolResult(output) {
        if (output === null || output === undefined) return '';
        if (typeof output === 'string') return output;
        try {
            return JSON.stringify(output, null, 2);
        } catch {
            return String(output);
        }
    }

    function parseProviderModels(text) {
        const parts = String(text || '')
            .split(/[\n,]/g)
            .map((item) => item.trim())
            .filter(Boolean);

        const unique = [];
        const seen = new Set();
        for (const model of parts) {
            if (seen.has(model)) continue;
            seen.add(model);
            unique.push(model);
        }
        return unique;
    }

    function normalizeProviderModels(provider) {
        const models = Array.isArray(provider?.models) ? provider.models : [];
        return models
            .map((item) => String(item || '').trim())
            .filter(Boolean);
    }

    ns.utils = {
        defineComputed,
        formatUptime,
        formatCountdown,
        formatScheduleParams,
        formatDate,
        formatToolResult,
        parseProviderModels,
        normalizeProviderModels,
    };
})(window.KakaDashboard);
