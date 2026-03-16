window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    const { api, API } = ns.services;

    function createAuthFeature() {
        return {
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
                            password: this.loginPassword,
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
                        this.loginError = data.detail || data.error || 'Đăng nhập thất bại';
                    }
                } catch (error) {
                    this.loginError = error.message || 'Lỗi kết nối';
                } finally {
                    this.loginLoading = false;
                }
            },

            async changePassword() {
                this.changePasswordError = '';

                if (this.newPassword.length < 4) {
                    this.changePasswordError = 'Mật khẩu mới phải có ít nhất 4 ký tự';
                    return;
                }
                if (this.newPassword !== this.confirmPassword) {
                    this.changePasswordError = 'Mật khẩu xác nhận không khớp';
                    return;
                }

                this.changePasswordLoading = true;
                try {
                    const data = await api('/api/auth/change-password', 'POST', {
                        old_password: this.oldPassword,
                        new_password: this.newPassword,
                    });
                    this.toast(data.message || 'Đã đổi mật khẩu!', 'success');
                    this.showChangePassword = false;
                    this.mustChangePassword = false;
                    this.oldPassword = '';
                    this.newPassword = '';
                    this.confirmPassword = '';
                } catch (error) {
                    this.changePasswordError = error.message || 'Đổi mật khẩu thất bại';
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
                } catch {
                    // ignore
                }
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
        };
    }

    ns.createAuthFeature = createAuthFeature;
})(window.KakaDashboard);
