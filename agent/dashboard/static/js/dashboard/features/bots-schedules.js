window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    const { api } = ns.services;

    function createBotsSchedulesFeature() {
        return {
            async loadBots() {
                try {
                    const res = await api('/api/bots');
                    this.bots = res.bots || [];
                } catch {
                    // ignore
                }
            },

            async startBot(name) {
                try {
                    const res = await api(`/api/bots/${name}/start`, 'POST');
                    this.toast(res.message, res.status === 'running' ? 'success' : 'error');
                    await this.loadBots();
                } catch (error) {
                    this.toast(`Failed to start ${name}: ${error.message}`, 'error');
                }
            },

            async stopBot(name) {
                try {
                    const res = await api(`/api/bots/${name}/stop`, 'POST');
                    this.toast(res.message, 'success');
                    await this.loadBots();
                } catch (error) {
                    this.toast(`Failed to stop ${name}: ${error.message}`, 'error');
                }
            },

            async restartBot(name) {
                try {
                    const res = await api(`/api/bots/${name}/restart`, 'POST');
                    this.toast(res.message, 'info');
                    await this.loadBots();
                } catch (error) {
                    this.toast(`Failed to restart ${name}: ${error.message}`, 'error');
                }
            },

            async toggleBotEnabled(name, enabled) {
                try {
                    await api('/api/config', 'POST', { key: `bots.${name}.enabled`, value: enabled });
                    this.toast(`${name} ${enabled ? 'enabled' : 'disabled'}`, 'success');
                    if (name === 'telegram') this.configForm.telegramEnabled = enabled;
                    if (name === 'discord') this.configForm.discordEnabled = enabled;
                    await this.loadBots();
                } catch (error) {
                    this.toast(`Failed to toggle ${name}: ${error.message}`, 'error');
                }
            },

            async loadSchedules() {
                try {
                    const res = await api('/api/schedules');
                    this.schedules = res.schedules || [];
                } catch {
                    // ignore
                }
            },

            async createSchedule() {
                const form = this.scheduleForm;

                if (!form.chat_id) {
                    this.toast('Vui lòng chọn user nhận kết quả (Chat ID)', 'error');
                    return;
                }

                let params = {};

                if (form.schedule_type === 'cron') {
                    if (form.cron_hour !== null && form.cron_hour !== '') params.hour = parseInt(form.cron_hour, 10);
                    if (form.cron_minute !== null && form.cron_minute !== '') params.minute = parseInt(form.cron_minute, 10);
                    if (form.cron_day_of_week && form.cron_day_of_week !== '*') params.day_of_week = form.cron_day_of_week;
                } else if (form.schedule_type === 'interval') {
                    if (form.interval_hours) params.hours = parseInt(form.interval_hours, 10);
                    if (form.interval_minutes) params.minutes = parseInt(form.interval_minutes, 10);
                    if (!params.hours && !params.minutes) params.minutes = 30;
                } else if (form.schedule_type === 'once') {
                    params.delay_minutes = parseInt(form.delay_minutes, 10) || 5;
                }

                try {
                    const res = await api('/api/schedules', 'POST', {
                        task: form.task,
                        schedule_type: form.schedule_type,
                        schedule_params: params,
                        interface_type: form.interface_type,
                        chat_id: form.chat_id,
                        description: form.description,
                        user_id: form.user_id || 'dashboard',
                    });
                    this.toast(`Schedule created: ${res.job_id}`, 'success');
                    this.showScheduleForm = false;
                    this.resetScheduleForm();
                    await this.loadSchedules();
                } catch (error) {
                    this.toast(`Failed to create schedule: ${error.message}`, 'error');
                }
            },

            async toggleSchedule(jobId) {
                try {
                    const res = await api(`/api/schedules/${jobId}`, 'PATCH');
                    const action = res.is_active ? 'resumed' : 'paused';
                    this.toast(`Schedule ${action}: ${jobId}`, 'info');
                    await this.loadSchedules();
                } catch (error) {
                    this.toast(`Toggle failed: ${error.message}`, 'error');
                }
            },

            async deleteSchedule(jobId) {
                if (!confirm(`Delete schedule ${jobId}?`)) return;
                try {
                    await api(`/api/schedules/${jobId}`, 'DELETE');
                    this.toast(`Schedule deleted: ${jobId}`, 'success');
                    await this.loadSchedules();
                } catch (error) {
                    this.toast(`Delete failed: ${error.message}`, 'error');
                }
            },

            resetScheduleForm() {
                this.scheduleForm = ns.createScheduleForm();
            },
        };
    }

    ns.createBotsSchedulesFeature = createBotsSchedulesFeature;
})(window.KakaDashboard);
