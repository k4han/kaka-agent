window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    const { api } = ns.services;

    function createChannelsFeature() {
        return {
            async loadChannels() {
                try {
                    const [tg, dc] = await Promise.all([
                        api('/api/pairing/telegram/users'),
                        api('/api/pairing/discord/users'),
                    ]);
                    this.channels.telegram.users = tg.users || [];
                    this.channels.discord.users = dc.users || [];
                } catch {
                    // ignore on auth errors
                }
            },

            async generatePairCode(channel) {
                try {
                    const res = await api(`/api/pairing/${channel}/generate`, 'POST');
                    this.channels[channel].activeCode = { code: res.code };
                    this.channels[channel].countdown = res.expires_in;
                    this.toast(`Mã pair ${channel}: ${res.code}`, 'success');
                    this._startCountdown(channel, res.expires_in);
                } catch (error) {
                    this.toast(`Lỗi tạo mã pair: ${error.message}`, 'error');
                }
            },

            _startCountdown(channel, seconds) {
                if (this._countdownIntervals[channel]) {
                    clearInterval(this._countdownIntervals[channel]);
                }

                this.channels[channel].countdown = seconds;
                this._countdownIntervals[channel] = setInterval(() => {
                    this.channels[channel].countdown -= 1;
                    if (this.channels[channel].countdown <= 0) {
                        clearInterval(this._countdownIntervals[channel]);
                        this._countdownIntervals[channel] = null;
                        this.channels[channel].activeCode = null;
                        this.channels[channel].countdown = 0;
                    }
                }, 1000);
            },

            async unpairUser(channel, chatId) {
                if (!confirm(`Unpair user ${chatId} từ ${channel}?`)) return;
                try {
                    await api(`/api/pairing/${channel}/${chatId}`, 'DELETE');
                    this.toast(`Đã unpair user ${chatId}`, 'success');
                    await this.loadChannels();
                } catch (error) {
                    this.toast(`Unpair thất bại: ${error.message}`, 'error');
                }
            },
        };
    }

    ns.createChannelsFeature = createChannelsFeature;
})(window.KakaDashboard);
