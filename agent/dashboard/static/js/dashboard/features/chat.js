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
                // Add to array
                this.chatMessages.push(normalized);
                console.log('Pushed message:', normalized.type, 'Total messages:', this.chatMessages.length);
                // Force Alpine.js to detect the change
                this.chatMessages = [...this.chatMessages];
                console.log('After force update, messages:', this.chatMessages.length);
                this.$nextTick(() => {
                    const container = document.getElementById('chatMessages');
                    if (container) {
                        console.log('Container found, scrolling to bottom');
                        container.scrollTop = container.scrollHeight;
                    } else {
                        console.log('Container NOT found!');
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
                if (!confirm('Bạn có chắc chắn muốn xóa toàn bộ lịch sử chat hiện tại?')) return;
                try {
                    this.stopChatStream();
                    const res = await api(`/api/chat/sessions/${this.chatSessionId}`, 'DELETE');
                    if (!res || res.ok !== true) {
                        throw new Error('Không xóa được lịch sử chat');
                    }
                    this.chatMessages = [];
                    this.chatError = '';
                    localStorage.removeItem('kaka-dashboard-chat-session');
                    this.chatSessionId = '';
                    this.toast('Đã xóa lịch sử chat', 'success');
                    setTimeout(() => this.ensureChatSession(), 500);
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

                // Tạo message trống cho assistant
                const assistantMsg = this._pushChatMessage({ type: 'assistant', text: '' });
                const assistantIdx = this.chatMessages.findIndex(m => m.id === assistantMsg.id);

                try {
                    // Non-streaming: đợi full response
                    const res = await fetch(`${API}/api/chat/sessions/${this.chatSessionId}/messages?stream=false`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        credentials: 'same-origin',
                        body: JSON.stringify({ text }),
                    });

                    if (res.status === 401) {
                        window.dispatchEvent(new CustomEvent('auth-expired'));
                        throw new Error('Session expired');
                    }
                    if (!res.ok) {
                        const err = await res.json().catch(() => ({ detail: res.statusText }));
                        throw new Error(err.detail || 'Chat request failed');
                    }

                    // Đọc toàn bộ response
                    const data = await res.json();
                    console.log('Chat response:', data);

                    // Cập nhật assistant message với text từ response
                    console.log('Updating assistant at idx:', assistantIdx, 'Response:', data.text);
                    if (assistantIdx !== -1) {
                        const fullText = data.text || data.content || '';
                        // Create new array to ensure Alpine.js detects change
                        const newMessages = [...this.chatMessages];
                        newMessages[assistantIdx] = {
                            ...newMessages[assistantIdx],
                            text: fullText.trim()
                        };
                        this.chatMessages = newMessages;
                        console.log('Updated messages:', this.chatMessages.map(m => m.type + ':' + m.text.substring(0, 20)));
                    }

                    // Xử lý tool_calls nếu có
                    if (data.tool_calls && data.tool_calls.length > 0) {
                        this._appendToolEvent({
                            type: 'tool_call',
                            text: '[tool_call]',
                            tool_calls: data.tool_calls,
                        });
                    }

                    // Xử lý tool_result nếu có
                    if (data.tool_result) {
                        this._appendToolEvent({
                            type: 'tool_result',
                            text: '[tool_result]',
                            tool_result: data.tool_result,
                        });
                    }

                } catch (error) {
                    this.chatError = error.message || 'Chat failed';
                    // Cập nhật assistant message với lỗi
                    if (assistantIdx !== -1) {
                        this.chatMessages[assistantIdx] = {
                            ...this.chatMessages[assistantIdx],
                            text: 'Lỗi: ' + (this.chatError)
                        };
                        this.chatMessages = this.chatMessages.slice();
                    }
                    this.toast(`Chat lỗi: ${this.chatError}`, 'error');
                } finally {
                    this.chatLoading = false;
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
