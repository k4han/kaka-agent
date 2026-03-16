window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    const API = '';

    async function api(endpoint, method = 'GET', body = null) {
        const opts = {
            method,
            headers: { 'Content-Type': 'application/json' },
            credentials: 'same-origin',
        };
        if (body) {
            opts.body = JSON.stringify(body);
        }
        const res = await fetch(`${API}${endpoint}`, opts);
        if (res.status === 401) {
            window.dispatchEvent(new CustomEvent('auth-expired'));
            throw new Error('Session expired');
        }
        if (!res.ok) {
            const err = await res.json().catch(() => ({ detail: res.statusText }));
            throw new Error(err.detail || 'Request failed');
        }
        return res.json();
    }

    ns.services = {
        API,
        api,
    };
})(window.KakaDashboard);
