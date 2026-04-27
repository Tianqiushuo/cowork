import { getApiUrl } from '../../config';
import { buildHeaders } from '../../request';
import { post, del, get } from '../../request';

export interface ChatHistoryResponse {
  messages: Record<string, unknown>[];
  status: string;
}

export const chatApi = {
  /** SSE 流式对话，返回原始 fetch Response */
  sendMessage: async (workspaceId: number, sessionId: number, input: string): Promise<Response> => {
    const url = getApiUrl('/user/chat');
    return fetch(url, {
      method: 'POST',
      headers: buildHeaders('POST'),
      body: JSON.stringify({
        workspace_id: workspaceId,
        session_id: sessionId,
        input: [{ role: 'user', content: [{ type: 'text', text: input }] }],
      }),
    });
  },

  stopChat: (workspaceId: number, sessionId: number) =>
    post<{ stopped: boolean }>('/user/chat/stop', { workspace_id: workspaceId, session_id: sessionId }),

  reconnect: async (workspaceId: number, sessionId: number): Promise<Response> => {
    const url = getApiUrl('/user/chat/reconnect');
    return fetch(url, {
      method: 'POST',
      headers: buildHeaders('POST'),
      body: JSON.stringify({
        workspace_id: workspaceId,
        session_id: sessionId,
      }),
    });
  },

  deleteSession: (sessionId: number) => del<void>(`/user/sessions/${sessionId}`),

  getHistory: (sessionId: number) => get<ChatHistoryResponse>(`/user/sessions/${sessionId}/history`),
};
