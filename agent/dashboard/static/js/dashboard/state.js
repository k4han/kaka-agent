window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    const pageTitles = {
        overview: 'Overview',
        chat: 'Admin Chat',
        bots: 'Messenger Bots',
        schedules: 'Scheduled Tasks',
        config: 'Configuration',
        providers: 'Providers',
        channels: 'Channels',
        logs: 'Logs',
    };

    const navItems = [
        { type: 'link', key: 'overview', label: 'Overview', icon: 'dashboard' },
        { type: 'link', key: 'chat', label: 'Chat', icon: 'chat_bubble' },
        { type: 'link', key: 'bots', label: 'Bots', icon: 'robot_2' },
        { type: 'link', key: 'schedules', label: 'Schedules', icon: 'calendar_today' },
        { type: 'divider', label: 'Settings & Logs' },
        { type: 'link', key: 'config', label: 'Config', icon: 'settings' },
        { type: 'link', key: 'providers', label: 'Providers', icon: 'database' },
        { type: 'link', key: 'channels', label: 'Channels', icon: 'hub' },
        { type: 'link', key: 'logs', label: 'Logs', icon: 'description' },
    ];

    function createScheduleForm() {
        return {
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
    }

    function createConfigForm() {
        return {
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
        };
    }

    function createProviderForm() {
        return {
            type: 'builtin',
            builtinKey: '',
            providerId: '',
            displayName: '',
            baseUrl: '',
            apiKey: '',
            modelsText: '',
            enabled: true,
        };
    }

    function createChannelsState() {
        return {
            telegram: { users: [], activeCode: null, countdown: 0 },
            discord: { users: [], activeCode: null, countdown: 0 },
        };
    }

    function createDashboardState() {
        return {
            page: 'overview',
            sidebarCollapsed: false,
            mobileMenuOpen: false,
            pageTitles: { ...pageTitles },
            navItems: navItems.map((item) => ({ ...item })),
            botFilter: 'all',
            logFilter: 'all',
            showBotForm: false,
            showProviderForm: false,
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
            connected: false,
            sseConnected: false,
            _eventSource: null,
            bots: [],
            schedules: [],
            logs: [],
            toasts: [],
            _toastId: 0,
            channels: createChannelsState(),
            _countdownIntervals: {},
            showScheduleForm: false,
            scheduleForm: createScheduleForm(),
            configForm: createConfigForm(),
            providers: [],
            builtinProviders: [],
            editingProviderId: '',
            providersLoading: false,
            providerForm: createProviderForm(),
            providerTestResult: null,
            providerTesting: false,
            modelOptions: [],
            chatMessages: [],
            chatInput: '',
            chatLoading: false,
            chatError: '',
            chatSessionId: localStorage.getItem('kaka-dashboard-chat-session') || '',
            chatController: null,
            _pollingInterval: null,
        };
    }

    ns.createDashboardState = createDashboardState;
    ns.createScheduleForm = createScheduleForm;
    ns.createConfigForm = createConfigForm;
    ns.createProviderForm = createProviderForm;
    ns.createChannelsState = createChannelsState;
})(window.KakaDashboard);
