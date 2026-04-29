/**
 * 工作区内聊天页 — 复用现有 Chat 逻辑，适配 WorkspaceLayout context
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useOutletContext } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { message, Space, Alert } from 'antd';
import { SparkCopyLine } from '@agentscope-ai/icons';
import { useIsMobile } from '@/hooks/useIsMobile';
import { useStreamRecovery } from '@/hooks/useStreamRecovery';
import {
  AgentScopeRuntimeWebUI,
  type IAgentScopeRuntimeWebUIRef,
  type IAgentScopeRuntimeWebUIOptions,
  type IAgentScopeRuntimeWebUIMessage,
  Stream,
} from '@agentscope-ai/chat';
// @ts-ignore
import AgentScopeRuntimeResponseBuilder from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/AgentScopeRuntime/Response/Builder.js';
// @ts-ignore
import { AgentScopeRuntimeRunStatus } from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/AgentScopeRuntime/types.js';
import { workspacesApi } from '@/api/modules/user/workspaces';
import { chatApi } from '@/api/modules/user/chat';
import { PlatformSessionApi } from '@/pages/user/Chat/sessionApi';
import { ModelSelector } from '@/layouts/ChatLayout';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';
import { FileManagerDrawer } from '@/components/FileManagerDrawer';
import { PlatformChatHeaderActions } from '@/components/PlatformChatHeaderActions';
import { PlatformChatMobileLeftHeader } from '@/components/PlatformChatMobileLeftHeader';
import { PlatformChatSessionsBrandedHeader } from '@/components/PlatformChatSessionsBrandedHeader';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import {
  getPlatformChatUiDefaults,
  makeReplaceMediaURL,
  mergeWelcomeWithWorkspace,
  mergeChatLeftHeaderTitle,
} from '@/pages/user/Chat/platformChatUiDefaults';
import { copyText, extractCopyableText, type CopyableResponse } from '@/pages/user/Chat/chatCopyUtils';
import chatAreaStyles from '@/pages/user/Chat/chatArea.module.less';

interface CustomWindow extends Window {
  currentSessionId?: string;
  currentUserId?: string;
  currentChannel?: string;
}
declare const window: CustomWindow;

function getToken(): string {
  try {
    const raw = localStorage.getItem('dc-auth-storage');
    if (!raw) return '';
    return JSON.parse(raw)?.state?.accessToken || '';
  } catch { return ''; }
}

function isFinalStatus(status?: string): boolean {
  return (
    status === AgentScopeRuntimeRunStatus.Completed ||
    status === AgentScopeRuntimeRunStatus.Failed ||
    status === AgentScopeRuntimeRunStatus.Canceled
  );
}

function hasRenderableOutput(response: any): boolean {
  if (response.status === AgentScopeRuntimeRunStatus.Failed) return true;
  return response.output?.some((m: any) => (m.content?.length ?? 0) > 0) ?? false;
}

function cloneMessages(messages: IAgentScopeRuntimeWebUIMessage[]): IAgentScopeRuntimeWebUIMessage[] {
  return JSON.parse(JSON.stringify(messages));
}

function getStreamingAssistantId(messages: IAgentScopeRuntimeWebUIMessage[]): string | null {
  return (
    [...messages].reverse().find((m) => {
      const msg = m as any;
      return msg.role === 'assistant' && (msg.msgStatus === 'generating' || (msg.cards?.length ?? 0) === 0);
    })?.id ||
    [...messages].reverse().find((m) => (m as any).role === 'assistant')?.id ||
    null
  );
}

export default function WorkspaceChatPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { workspaceId, workspace, toggleWorkspaceSider } = useOutletContext<WorkspaceContext>();
  const chatRef = useRef<IAgentScopeRuntimeWebUIRef>(null);
  const uiDefaults = useMemo(() => getPlatformChatUiDefaults(t), [t]);
  const welcome = useMemo(() => mergeWelcomeWithWorkspace(t, workspace), [t, workspace]);
  const leftHeaderTitle = useMemo(() => mergeChatLeftHeaderTitle(t, workspace), [t, workspace]);
  const currentPlatformIdRef = useRef<number | null>(null);
  const sessionIdMap = useRef<Map<string, number>>(new Map());
  const sessionApi = useMemo(() => new PlatformSessionApi(workspaceId), [workspaceId]);
  const [fileDrawerOpen, setFileDrawerOpen] = useState(false);
  const openFileDrawer = useCallback(() => setFileDrawerOpen(true), []);
  const isMobile = useIsMobile();

  // SSE 断连兜底恢复
  useStreamRecovery(chatRef, currentPlatformIdRef);

  const [isIMSession, setIsIMSession] = useState(false);

  useEffect(() => {
    sessionApi.setChatRef(chatRef);
    return () => sessionApi.setChatRef(null);
  }, [sessionApi]);

  useEffect(() => {
    sessionApi.onSessionIdResolved = (tempId: string, realId: string) => {
      const platformId = sessionIdMap.current.get(tempId);
      if (platformId) sessionIdMap.current.set(realId, platformId);
      // 立即同步 realId 并清除缓存
      (sessionApi as any).syncRealId?.(tempId, realId);
    };
    return () => { sessionApi.onSessionIdResolved = null; };
  }, [sessionApi]);

  const refreshIMSessionFlag = useCallback(async () => {
    const sid = window.currentSessionId;
    if (!sid) {
      setIsIMSession(false);
      return;
    }
    const resolved = sessionApi.getRealIdForSession(sid);
    const matchId = resolved ?? sid;
    try {
      const sessions = await workspacesApi.listSessions(workspaceId);
      const session = sessions.find(
        (s) => String(s.id) === sid || String(s.id) === matchId,
      );
      setIsIMSession(session?.is_channel_fixed || false);
    } catch {
      setIsIMSession(false);
    }
  }, [workspaceId, sessionApi]);

  useEffect(() => {
    sessionApi.onCurrentSessionChanged = () => {
      void refreshIMSessionFlag();
    };
    return () => {
      sessionApi.onCurrentSessionChanged = null;
    };
  }, [sessionApi, refreshIMSessionFlag]);

  useEffect(() => {
    void refreshIMSessionFlag();
  }, [refreshIMSessionFlag]);

  const wrappedSessionApi = useMemo(() => ({
    getSessionList: sessionApi.getSessionList.bind(sessionApi),
    getSession: sessionApi.getSession.bind(sessionApi),
    createSession: sessionApi.createSession.bind(sessionApi),
    updateSession: sessionApi.updateSession.bind(sessionApi),
    removeSession: sessionApi.removeSession.bind(sessionApi),
  }), [sessionApi]);

  const persistSessionMessages = useCallback(
    async (sessionId: string, messages: IAgentScopeRuntimeWebUIMessage[]) => {
      await sessionApi.updateSession({ id: sessionId, messages: cloneMessages(messages) } as any);
    },
    [sessionApi],
  );

  const persistStreamSession = useCallback(
    (sessionId: string, readableStream: ReadableStream<Uint8Array>) => {
      const initialMessages = cloneMessages(
        (chatRef.current as any)?.messages?.getMessages?.() as IAgentScopeRuntimeWebUIMessage[] || [],
      );
      const responseBuilder = new AgentScopeRuntimeResponseBuilder({
        id: '', status: AgentScopeRuntimeRunStatus.Created, created_at: 0,
      });
      const assistantId = getStreamingAssistantId(initialMessages) || `stream-${sessionId}`;

      void (async () => {
        let cached = [...initialMessages];
        try {
          for await (const chunk of Stream({ readableStream })) {
            let data: unknown;
            try { data = JSON.parse(chunk.data); } catch { continue; }
            const response = responseBuilder.handle(data as never) as any;
            const isFinal = isFinalStatus(response.status);
            const hasOutput = hasRenderableOutput(response);
            const existingAssistant = cached.find((m) => m.id === assistantId);
            const prevData = (existingAssistant as any)?.cards?.find(
              (c: any) => c.code === 'AgentScopeRuntimeResponseCard',
            )?.data;
            let nextData: any = null;
            if (hasOutput) nextData = { ...response };
            else if (isFinal && prevData) nextData = { ...prevData, status: response.status ?? prevData.status };
            if (nextData) {
              const assistantMsg: any = {
                ...(existingAssistant || { id: assistantId, role: 'assistant' }),
                id: assistantId, role: 'assistant',
                cards: [{ code: 'AgentScopeRuntimeResponseCard', data: nextData }],
                msgStatus: isFinal ? 'finished' : 'generating',
              };
              const idx = cached.findIndex((m) => m.id === assistantId);
              cached = idx >= 0
                ? [...cached.slice(0, idx), assistantMsg, ...cached.slice(idx + 1)]
                : [...cached, assistantMsg];
              await persistSessionMessages(sessionId, cached);
            }
            if (!isFinal) continue;
          }
        } catch (e) {
          console.error('[persistStreamSession] error:', e);
        }
      })();
    },
    [persistSessionMessages],
  );

  const copyResponse = useCallback(
    async (response: CopyableResponse) => {
      try {
        await copyText(extractCopyableText(response));
        message.success(t('chat.copied'));
      } catch {
        message.error(t('chat.copy_failed'));
      }
    },
    [t],
  );

  const replaceMediaURL = useMemo(() => makeReplaceMediaURL(workspaceId), [workspaceId]);

  const customFetch = useCallback(async (data: {
    input?: any[];
    biz_params?: any;
    signal?: AbortSignal;
    reconnect?: boolean;
    session_id?: string;
    user_id?: string;
    channel?: string;
  }): Promise<Response> => {
    const token = getToken();
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const uiSessionId = data.session_id ?? window.currentSessionId ?? '';
    let platformId = sessionIdMap.current.get(uiSessionId);
    if (!platformId) {
      const num = Number(uiSessionId);
      if (!isNaN(num) && num > 0 && num < 1e9) {
        platformId = num;
        sessionIdMap.current.set(uiSessionId, num);
      }
    }
    // 如果是 timestamp（本地临时 session），使用 sessionApi 等待预创建的后端 session
    if (!platformId) {
      const resolvedId = await sessionApi.awaitBackendSessionId(uiSessionId);
      if (!resolvedId) {
        return new Response(JSON.stringify({ error: '创建会话失败' }), { status: 500 });
      }
      platformId = resolvedId;
      sessionIdMap.current.set(uiSessionId, platformId);
      sessionIdMap.current.set(String(platformId), platformId);
    }
    currentPlatformIdRef.current = platformId;

    const { input = [], biz_params } = data;
    const lastMsg = input[input.length - 1];
    const rewrittenInput = lastMsg?.content && Array.isArray(lastMsg.content)
      ? [{
          ...lastMsg,
          content: lastMsg.content.map((part: any) => {
            const p = { ...part };
            const toStoredName = (v: string) => {
              const m = v.match(/\/chat\/files\/\d+\/(.+)$/);
              return m ? m[1] : v;
            };
            if (p.type === 'image' && typeof p.image_url === 'string') p.image_url = toStoredName(p.image_url);
            if (p.type === 'file' && typeof p.file_url === 'string') p.file_url = toStoredName(p.file_url);
            if (p.type === 'audio' && typeof p.audio_url === 'string') { p['data'] = toStoredName(p.audio_url); delete p.audio_url; }
            if (p.type === 'video' && typeof p.video_url === 'string') p.video_url = toStoredName(p.video_url);
            return p;
          }),
        }]
      : input.slice(-1);

    const response = await fetch('/api/v1/user/chat', {
      method: 'POST',
      headers,
      body: JSON.stringify({
        workspace_id: workspaceId,
        session_id: platformId,
        input: rewrittenInput,
        stream: true,
        ...biz_params,
      }),
      signal: data.signal,
    });

    if (!response.ok || !response.body) return response;
    const [uiStream, cacheStream] = response.body.tee();
    persistStreamSession(uiSessionId, cacheStream);
    return new Response(uiStream, { status: response.status, statusText: response.statusText, headers: response.headers });
  }, [workspaceId, sessionApi, persistStreamSession]);

  const mobileLeftHeader = useMemo(
    () => (
      <PlatformChatMobileLeftHeader
        title={leftHeaderTitle}
        onBack={() => navigate('/user/workspaces')}
      />
    ),
    [leftHeaderTitle, navigate],
  );

  const desktopSessionsHeader = useMemo(
    () => <PlatformChatSessionsBrandedHeader title={leftHeaderTitle} />,
    [leftHeaderTitle],
  );

  const headerExtra = useMemo(() => (
    <Space
      size={isMobile ? 4 : 8}
      wrap
      align="center"
      style={{
        flex: 1,
        minWidth: 0,
        justifyContent: 'flex-end',
        display: 'flex',
      }}
    >
      {!isMobile && (
        <ModelSelector
          wid={workspaceId}
          defaultModelId={workspace?.default_model_id ?? null}
          showInlineLabel
        />
      )}
      <PlatformChatHeaderActions
        sessionApi={sessionApi}
        workspaceId={workspaceId}
        defaultModelId={workspace?.default_model_id ?? null}
        onFilesClick={openFileDrawer}
        onWorkspaceMenuToggle={toggleWorkspaceSider}
      />
    </Space>
  ), [
    workspaceId,
    workspace?.default_model_id,
    isMobile,
    sessionApi,
    openFileDrawer,
    toggleWorkspaceSider,
  ]);

  const options = useMemo((): IAgentScopeRuntimeWebUIOptions => ({
    ...uiDefaults,
    welcome,
    theme: {
      ...uiDefaults.theme,
      leftHeader: isMobile
        ? mobileLeftHeader
        : desktopSessionsHeader,
      rightHeader: headerExtra,
    },
    session: { multiple: true, hideBuiltInSessionList: true, api: wrappedSessionApi },
    api: {
      ...uiDefaults.api,
      fetch: customFetch,
      replaceMediaURL,
      cancel: () => {
        const platformId = currentPlatformIdRef.current;
        if (platformId) chatApi.stopChat(workspaceId, platformId).catch(() => {});
      },
      reconnect: async (data: { session_id?: string; signal?: AbortSignal }): Promise<Response> => {
        const uiSessionId = data.session_id ?? window.currentSessionId ?? '';
        let platformId = sessionIdMap.current.get(uiSessionId);
        if (!platformId) {
          const num = Number(uiSessionId);
          if (!isNaN(num) && num > 0 && num < 1e9) platformId = num;
        }
        if (!platformId || !workspaceId) return new Response(null, { status: 404 });
        return chatApi.reconnect(workspaceId, platformId);
      },
    },
    sender: {
      ...uiDefaults.sender,
      attachments: {
        accept: 'image/*,application/pdf,.txt,.md,.csv,.xlsx,.docx',
        customRequest: async (opts: any) => {
          try {
            if (opts.file.size / 1024 / 1024 > 10) {
              message.error('文件大小不能超过 10MB');
              return opts.onError?.(new Error('文件过大'));
            }
            opts.onProgress?.({ percent: 0 });
            const formData = new FormData();
            formData.append('file', opts.file);
            formData.append('workspace_id', String(workspaceId));
            const token = getToken();
            const res = await fetch('/api/v1/user/chat/upload', {
              method: 'POST',
              headers: token ? { Authorization: `Bearer ${token}` } : {},
              body: formData,
            });
            if (!res.ok) throw new Error('上传失败');
            const respData = await res.json();
            opts.onProgress?.({ percent: 100 });
            opts.onSuccess({ url: `/api/v1/user/chat/files/${workspaceId}/${respData.url || respData.file_name || ''}` });
          } catch (e) {
            opts.onError?.(e instanceof Error ? e : new Error(String(e)));
          }
        },
      },
    },
    actions: {
      list: [
        {
          icon: (
            <span title={t('chat.copy')}>
              <SparkCopyLine />
            </span>
          ),
          onClick: ({ data }: { data: CopyableResponse }) => {
            void copyResponse(data);
          },
        },
      ],
      replace: true,
    },
  } as unknown as IAgentScopeRuntimeWebUIOptions), [uiDefaults, welcome, mobileLeftHeader, desktopSessionsHeader, isMobile, wrappedSessionApi, customFetch, headerExtra, workspaceId, replaceMediaURL, copyResponse, t]);

  return (
    <div style={{ flex: 1, minHeight: 0, width: '100%', display: 'flex', flexDirection: 'column' }}>
      {isIMSession && (
        <Alert
          message="IM 会话只读"
          description="此会话来自 IM 渠道，只能在 IM 客户端发送消息"
          type="info"
          showIcon
          style={{
            margin: isMobile ? '12px 12px 0 12px' : '16px 16px 0 16px',
            flexShrink: 0,
          }}
        />
      )}
      <div
        className={chatAreaStyles.chatMessagesArea}
        data-im-readonly={isIMSession ? 'true' : undefined}
        style={{ flex: 1, minHeight: 0 }}
      >
        <ErrorBoundary>
          <AgentScopeRuntimeWebUI ref={chatRef} options={options} />
        </ErrorBoundary>
      </div>
      <FileManagerDrawer
        open={fileDrawerOpen}
        onClose={() => setFileDrawerOpen(false)}
        workspaceId={workspaceId}
      />
    </div>
  );
}
