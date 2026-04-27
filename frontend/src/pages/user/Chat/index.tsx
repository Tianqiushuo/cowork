/**
 * 聊天页面 — 完全仿照 CoPaw console/src/pages/Chat/index.tsx
 *
 * 与 CoPaw 的唯一区别：
 *   1. customFetch URL：/console/chat → /api/v1/user/chat（附带 workspace_id）
 *   2. sessionApi 用平台 API（workspacesApi / chatApi）替代 CoPaw 的 api 模块
 *   3. Auth：CoPaw token → 我们的 JWT token
 *
 * SSE 格式、tee()、persistStreamSession、updateSession 机制完全一致。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useResponsive } from 'ahooks';
import { useIsMobile } from '@/hooks/useIsMobile';
import { useNavigate, useOutletContext } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { message, Alert, Space } from 'antd';
import { SparkCopyLine } from '@agentscope-ai/icons';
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
import { PlatformSessionApi } from './sessionApi';
import type { ChatContext } from '@/layouts/ChatLayout';
import { ROUTES } from '@/router/constants';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import { PlatformChatHeaderActions } from '@/components/PlatformChatHeaderActions';
import { PlatformChatMobileLeftHeader } from '@/components/PlatformChatMobileLeftHeader';
import { PlatformChatSessionsBrandedHeader } from '@/components/PlatformChatSessionsBrandedHeader';
import {
  getPlatformChatUiDefaults,
  makeReplaceMediaURL,
  mergeWelcomeWithWorkspace,
  mergeChatLeftHeaderTitle,
} from '@/pages/user/Chat/platformChatUiDefaults';
import { copyText, extractCopyableText, type CopyableResponse } from '@/pages/user/Chat/chatCopyUtils';
import chatAreaStyles from '@/pages/user/Chat/chatArea.module.less';

// ─── window 全局（与 CoPaw 完全一致）────────────────────────────────
interface CustomWindow extends Window {
  currentSessionId?: string;
  currentUserId?: string;
  currentChannel?: string;
}
declare const window: CustomWindow;

// ─── 辅助函数 ──────────────────────────────────────────────────────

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

// ─── 主组件 ────────────────────────────────────────────────────────

export default function ChatPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { workspaceId, workspace, headerExtra, openFileDrawer } = useOutletContext<ChatContext>();
  const isMobile = useIsMobile();
  /** 与 AgentScopeRuntimeWebUI 内 narrowMode（!responsive.lg，lg=992）一致，避免窄屏仍走对象 leftHeader 而显示库默认 LOGO */
  const responsive = useResponsive();
  const chatNarrowLayout = responsive?.lg !== true;
  const chatRef = useRef<IAgentScopeRuntimeWebUIRef>(null);
  const uiDefaults = useMemo(() => getPlatformChatUiDefaults(t), [t]);
  const welcome = useMemo(() => mergeWelcomeWithWorkspace(t, workspace), [t, workspace]);
  const leftHeaderTitle = useMemo(() => mergeChatLeftHeaderTitle(t, workspace), [t, workspace]);

  // 检测当前会话是否为 IM 会话
  const [isIMSession, setIsIMSession] = useState(false);

  // 平台 session ID（数字），用于 stopChat
  const currentPlatformIdRef = useRef<number | null>(null);
  // window.currentSessionId 是组件的 sessionId（字符串），customFetch 读取
  // 平台 sessionIdMap：window.currentSessionId → 平台数字 ID
  const sessionIdMap = useRef<Map<string, number>>(new Map());

  // SessionApi 实例（仿 CoPaw 的单例）
  const sessionApi = useMemo(() => new PlatformSessionApi(workspaceId), [workspaceId]);

  useEffect(() => {
    sessionApi.setChatRef(chatRef);
    return () => sessionApi.setChatRef(null);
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

  // 连接 onSessionIdResolved 回调：当 tempId 解析为 realId 时，同步到 sessionIdMap
  useEffect(() => {
    sessionApi.onSessionIdResolved = (tempId: string, realId: string) => {
      const platformId = sessionIdMap.current.get(tempId);
      if (platformId) {
        sessionIdMap.current.set(realId, platformId);
      }
      // 立即同步 realId 并清除缓存
      (sessionApi as any).syncRealId?.(tempId, realId);
    };
    return () => {
      sessionApi.onSessionIdResolved = null;
    };
  }, [sessionApi]);

  // 连接 onSessionRemoved 回调：处理会话删除
  useEffect(() => {
    sessionApi.onSessionRemoved = async (removedId: string) => {
      // 如果删除的是当前会话，刷新会话列表让组件自动切换
      const currentId = window.currentSessionId;
      if (currentId === removedId || String(currentId) === String(removedId)) {
        try {
          await sessionApi.getSessionList();
        } catch (e) {
          console.error('Failed to refresh session list after delete:', e);
        }
      }
    };
    return () => {
      sessionApi.onSessionRemoved = null;
    };
  }, [sessionApi]);

  // ── wrappedSessionApi（仿 CoPaw 的 wrappedSessionApi）─────────────
  const wrappedSessionApi = useMemo(() => ({
    getSessionList: sessionApi.getSessionList.bind(sessionApi),
    getSession: sessionApi.getSession.bind(sessionApi),
    createSession: sessionApi.createSession.bind(sessionApi),
    updateSession: sessionApi.updateSession.bind(sessionApi),
    removeSession: sessionApi.removeSession.bind(sessionApi),
  }), [sessionApi]);

  // ── persistStreamSession（完全仿 CoPaw）──────────────────────────
  const persistSessionMessages = useCallback(
    async (sessionId: string, messages: IAgentScopeRuntimeWebUIMessage[]) => {
      await sessionApi.updateSession({ id: sessionId, messages: cloneMessages(messages) } as any);
    },
    [sessionApi],
  );

  const persistStreamSession = useCallback(
    (sessionId: string, readableStream: ReadableStream<Uint8Array>) => {
      // 从组件内部获取当前消息列表（含用户消息）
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
            if (hasOutput) {
              nextData = { ...response };
            } else if (isFinal && prevData) {
              nextData = { ...prevData, status: response.status ?? prevData.status };
            }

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

  // ── customFetch（仿 CoPaw，只改 URL 和请求体）──────────────────────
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

    // 读取 window.currentSessionId（由 sessionApi.updateWindowVariables 设置）
    // 这是组件的 session ID 字符串（可能是 timestamp 或数字字符串）
    const uiSessionId = data.session_id ?? window.currentSessionId ?? '';

    // 将 uiSessionId 映射到平台数字 ID
    let platformId = sessionIdMap.current.get(uiSessionId);
    if (!platformId) {
      const num = Number(uiSessionId);
      // 只有小于 1e9 的数字才是真实的数据库 ID，timestamp 通常 > 1e12
      if (!isNaN(num) && num > 0 && num < 1e9) {
        platformId = num;
        sessionIdMap.current.set(uiSessionId, num);
      }
    }

    // 如果是 timestamp（本地临时 session），等待预创建的后端 session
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

    // 处理附件 URL（完整 URL → 相对存储名，与 CoPaw 的 toStoredName 逻辑一致）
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

    // 调用平台后端（只有 URL 和参数与 CoPaw 不同）
    const requestBody = {
      workspace_id: workspaceId,   // 平台参数
      session_id: platformId,       // 平台数字 session ID
      input: rewrittenInput,
      stream: true,
      ...biz_params,
    };

    const response = await fetch('/api/v1/user/chat', {
      method: 'POST',
      headers,
      body: JSON.stringify(requestBody),
      signal: data.signal,
    });

    if (!response.ok || !response.body) return response;

    return response;
  }, [workspaceId, sessionApi, persistStreamSession]);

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

  const mobileLeftHeader = useMemo(
    () => (
      <PlatformChatMobileLeftHeader
        title={leftHeaderTitle}
        onBack={() => navigate(ROUTES.USER_PLAZA)}
      />
    ),
    [leftHeaderTitle, navigate],
  );

  const desktopSessionsHeader = useMemo(
    () => <PlatformChatSessionsBrandedHeader title={leftHeaderTitle} />,
    [leftHeaderTitle],
  );

  // ── options（对齐 CoPaw console：welcome / theme / sender 基线 + 平台 API）────────
  const options = useMemo((): IAgentScopeRuntimeWebUIOptions => {
    return {
      ...uiDefaults,
      welcome,
      theme: {
        ...uiDefaults.theme,
        leftHeader: chatNarrowLayout
          ? mobileLeftHeader
          : desktopSessionsHeader,
        rightHeader: (
          <Space
            size={isMobile ? 4 : 8}
            wrap
            align="center"
            style={{
              flex: 1,
              minWidth: 0,
              justifyContent: 'flex-end',
              display: 'flex',
              rowGap: 4,
            }}
          >
            {headerExtra}
            <PlatformChatHeaderActions
              sessionApi={sessionApi}
              workspaceId={workspaceId}
              defaultModelId={workspace?.default_model_id ?? null}
              onFilesClick={openFileDrawer}
            />
          </Space>
        ),
      },
      session: {
        multiple: true,
        hideBuiltInSessionList: true,
        api: wrappedSessionApi,
      },
      api: {
        ...uiDefaults.api,
        fetch: customFetch,
        replaceMediaURL,
        cancel: () => {
          const platformId = currentPlatformIdRef.current;
          if (platformId) {
            chatApi.stopChat(workspaceId, platformId).catch(() => {});
          }
        },
        reconnect: async (data: { session_id?: string; signal?: AbortSignal }): Promise<Response> => {
          const uiSessionId = data.session_id ?? window.currentSessionId ?? '';
          let platformId = sessionIdMap.current.get(uiSessionId);
          if (!platformId) {
            const num = Number(uiSessionId);
            if (!isNaN(num) && num > 0 && num < 1e9) {
              platformId = num;
            }
          }
          if (!platformId || !workspaceId) {
            return new Response(null, { status: 404 });
          }
          return chatApi.reconnect(workspaceId, platformId);
        },
      },
      sender: {
        ...uiDefaults.sender,
        attachments: {
          accept: 'image/*,application/pdf,.txt,.md,.csv,.xlsx,.docx',
          customRequest: async (opts: {
            file: File;
            onSuccess: (body: { url?: string }) => void;
            onError?: (e: Error) => void;
            onProgress?: (e: { percent?: number }) => void;
          }) => {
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
    } as unknown as IAgentScopeRuntimeWebUIOptions;
  }, [
    uiDefaults,
    welcome,
    leftHeaderTitle,
    mobileLeftHeader,
    desktopSessionsHeader,
    wrappedSessionApi,
    customFetch,
    headerExtra,
    openFileDrawer,
    workspace?.default_model_id,
    workspaceId,
    sessionApi,
    replaceMediaURL,
    copyResponse,
    t,
    isMobile,
    chatNarrowLayout,
  ]);

  return (
    <div
      style={{
        flex: 1,
        minHeight: 0,
        width: '100%',
        display: 'flex',
        flexDirection: 'column',
      }}
    >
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
    </div>
  );
}
