window.KakaDashboard = window.KakaDashboard || {};

(function (ns) {
    const { api, API } = ns.services;
    const { formatToolResult } = ns.utils;

    function createChatFeature() {
        return {
            async ensureChatSession() {
                try {
                    const res = await api('/api/chat/sessions', 'POST');
                    this.chatSessionId = res.session_id || '';
                    if (this.chatSessionId) {
                        localStorage.setItem('kaka-dashboard-chat-session', this.chatSessionId);
                        await this.loadChatHistory();
                    }
                } catch (error) {
                    this.chatError = error.message || 'Không tạo được chat session';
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
                } catch (error) {
                    this.chatError = error.message || 'Không tải được lịch sử chat';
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
                const message = this.chatMessages.find((item) => item.id === messageId);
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
                if (!confirm('Xóa toàn bộ lịch sử chat hiện tại?')) return;
                try {
                    this.stopChatStream();
                    const res = await api(`/api/chat/sessions/${this.chatSessionId}`, 'DELETE');
                    if (!res || res.ok !== true) {
                        throw new Error('Không xóa được lịch sử chat');
                    }
                    this.chatMessages = [];
                    this.chatError = '';
                    this.toast('Đã xóa lịch sử chat', 'success');
                } catch (error) {
                    this.toast(`Xóa chat thất bại: ${error.message}`, 'error');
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
                            const line = rawEvent.split('\n').find((item) => item.startsWith('data: '));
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
                } catch (error) {
                    if (error.name !== 'AbortError') {
                        this.chatError = error.message || 'Chat failed';
                        this.toast(`Chat lỗi: ${this.chatError}`, 'error');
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
                return formatToolResult(output);
            },
        };
    }

    ns.createChatFeature = createChatFeature;
})(window.KakaDashboard);
