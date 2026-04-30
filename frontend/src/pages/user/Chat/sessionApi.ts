/**
 * Platform SessionApi — 完全仿照 CoPaw 的 sessionApi/index.ts
 * 只替换了 API 调用：
 *   api.listChats()     → workspacesApi.listSessions(workspaceId)
 *   api.getChat(id)     → chatApi.getHistory(platformId)
 *   api.createChat()    → workspacesApi.createSession(workspaceId)
 *   api.deleteChat(id)  → chatApi.deleteSession(platformId)
 *
 * 内存管理、window.currentSessionId、tempId→realId 解析等完全照搬 CoPaw。
 */

import type {
  IAgentScopeRuntimeWebUISession,
  IAgentScopeRuntimeWebUISessionAPI,
  IAgentScopeRuntimeWebUIMessage,
  IAgentScopeRuntimeWebUIRef,
} from '@agentscope-ai/chat';
import { workspacesApi } from '@/api/modules/user/workspaces';
import { chatApi } from '@/api/modules/user/chat';

// ─── 常量 ─────────────────────────────────────────────────────────────
const DEFAULT_USER_ID = 'default';
const DEFAULT_CHANNEL = 'console';
const DEFAULT_SESSION_NAME = 'New Chat';

// ─── window 全局（供 customFetch 读取）───────────────────────────────
interface CustomWindow extends Window {
  currentSessionId?: string;
  currentUserId?: string;
  currentChannel?: string;
}
declare const window: CustomWindow;

// ─── 类型 ─────────────────────────────────────────────────────────────
interface ExtendedSession extends IAgentScopeRuntimeWebUISession {
  sessionId: string;
  userId: string;
  channel: string;
  meta: Record<string, unknown>;
  realId?: string;   // 临时 timestamp ID 解析后的真实后端 ID
  status?: 'idle' | 'running';
  /** 后端是否仍在生成中，用于触发库的 SSE 重连 */
  generating?: boolean;
  /** 后端创建时间，供右侧会话抽屉展示与排序 */
  createdAt?: string | null;
}

const LIVE_MESSAGE_STATUSES = new Set(['generating', 'created', 'in_progress']);

function hasLiveMessages(messages?: IAgentScopeRuntimeWebUIMessage[]): boolean {
  if (!messages?.length) return false;
  return messages.some((msg) => {
    const st = (msg as any).msgStatus as string | undefined;
    if (st && LIVE_MESSAGE_STATUSES.has(st)) return true;
    const cards = (msg as any).cards as { data?: { status?: string } }[] | undefined;
    return cards?.some((c) => c.data?.status && LIVE_MESSAGE_STATUSES.has(c.data.status)) ?? false;
  });
}

function hasMessages(messages?: IAgentScopeRuntimeWebUIMessage[]): boolean {
  return (messages?.length ?? 0) > 0;
}

function shouldPreferLocalMessages(local?: IAgentScopeRuntimeWebUIMessage[], remote?: IAgentScopeRuntimeWebUIMessage[]): boolean {
  if (!hasMessages(local)) return false;
  if (!hasMessages(remote)) return true;
  return (remote?.length ?? 0) < (local?.length ?? 0);
}

function isLocalTimestamp(id: string): boolean {
  return /^\d{13}$/.test(id);
}

function generateId(): string {
  return `${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
}

// ─── 消息格式转换（后端扁平 → card 格式）────────────────────────────

export interface BackendMsg {
  role: string;
  content: string | { type: string; text?: string; [k: string]: unknown }[];
  type?: string;
  id?: string;
  sequence_number?: number;
  [k: string]: unknown;
}

function buildUserCard(msg: BackendMsg): IAgentScopeRuntimeWebUIMessage {
  const contentParts = Array.isArray(msg.content)
    ? msg.content.map((c) => ({ type: c.type, text: c.text, status: 'created' }))
    : [{ type: 'text', text: String(msg.content || ''), status: 'created' }];
  return {
    id: msg.id || generateId(),
    role: 'user',
    cards: [{
      code: 'AgentScopeRuntimeRequestCard',
      data: { input: [{ role: 'user', type: 'message', content: contentParts }] },
    }],
  } as any;
}

function buildResponseCard(outputMessages: BackendMsg[]): IAgentScopeRuntimeWebUIMessage {
  const now = Math.floor(Date.now() / 1000);
  const maxSeq = outputMessages.reduce((m, o) => Math.max(m, o.sequence_number || 0), 0);
  return {
    id: generateId(),
    role: 'assistant',
    msgStatus: 'finished',
    cards: [{
      code: 'AgentScopeRuntimeResponseCard',
      data: {
        id: `response_${generateId()}`,
        object: 'response',
        status: 'completed',
        created_at: now,
        completed_at: now,
        sequence_number: maxSeq + 1,
        error: null,
        usage: null,
        output: outputMessages.map((m) => ({
          ...m,
          role: m.type === 'plugin_call_output' && m.role === 'system' ? 'tool' : m.role,
          metadata: null,
        })),
      },
    }],
  } as any;
}

export function convertMessages(messages: BackendMsg[]): IAgentScopeRuntimeWebUIMessage[] {
  const result: IAgentScopeRuntimeWebUIMessage[] = [];
  let i = 0;
  while (i < messages.length) {
    if (messages[i].role === 'user') {
      result.push(buildUserCard(messages[i++]));
    } else {
      const group: BackendMsg[] = [];
      while (i < messages.length && messages[i].role !== 'user') group.push(messages[i++]);
      if (group.length) result.push(buildResponseCard(group));
    }
  }
  return result;
}

// ─── SessionApi 类（完全仿 CoPaw）────────────────────────────────────

export class PlatformSessionApi implements IAgentScopeRuntimeWebUISessionAPI {
  private workspaceId: number;
  private sessionList: ExtendedSession[] = [];
  private resolvingSessionIds = new Set<string>();
  private sessionListRequest: Promise<IAgentScopeRuntimeWebUISession[]> | null = null;
  private sessionRequests = new Map<string, Promise<IAgentScopeRuntimeWebUISession>>();
  private pendingBackendSessions = new Map<string, Promise<number | null>>();
  /** 独立于 sessionList 的 tempId → realId 映射，防止 sessionList 被替换后丢失 */
  private resolvedRealIds = new Map<string, string>();

  onSessionIdResolved: ((tempId: string, realId: string) => void) | null = null;
  onSessionRemoved: ((removedId: string) => void) | null = null;
  /** 当前会话 id（window.currentSessionId）变化时触发，供聊天页单次刷新 IM 状态等 */
  onCurrentSessionChanged: (() => void) | null = null;

  private chatRef: { current: IAgentScopeRuntimeWebUIRef | null } | null = null;
  /** 避免同一会话多次 updateWindowVariables 时重复触发 listSessions */
  private lastNotifiedWindowSessionId: string | undefined = undefined;

  constructor(workspaceId: number) {
    this.workspaceId = workspaceId;
  }

  private emitCurrentSessionChanged(force: boolean): void {
    const cur = window.currentSessionId;
    if (!force && cur === this.lastNotifiedWindowSessionId) return;
    this.lastNotifiedWindowSessionId = cur;
    try {
      this.onCurrentSessionChanged?.();
    } catch (e) {
      console.error('[PlatformSessionApi] onCurrentSessionChanged error:', e);
    }
  }

  setChatRef(ref: { current: IAgentScopeRuntimeWebUIRef | null } | null): void {
    this.chatRef = ref;
  }

  // ── 内部辅助 ──────────────────────────────────────────────────────

  private findSessionIndexByAnyId(id?: string | null): number {
    if (!id) return -1;
    return this.sessionList.findIndex((s) => {
      const e = s as ExtendedSession;
      return e.id === id || e.realId === id || e.sessionId === id;
    });
  }

  private findSessionByAnyId(id?: string | null): ExtendedSession | null {
    const idx = this.findSessionIndexByAnyId(id);
    return idx >= 0 ? (this.sessionList[idx] as ExtendedSession) : null;
  }

  private updateWindowVariables(session: ExtendedSession): void {
    window.currentSessionId = session.sessionId || '';
    window.currentUserId = session.userId || DEFAULT_USER_ID;
    window.currentChannel = session.channel || DEFAULT_CHANNEL;
    this.emitCurrentSessionChanged(false);
  }

  private createEmptySession(sessionId: string): ExtendedSession {
    window.currentSessionId = sessionId;
    window.currentUserId = DEFAULT_USER_ID;
    window.currentChannel = DEFAULT_CHANNEL;
    this.emitCurrentSessionChanged(false);
    return {
      id: sessionId, name: DEFAULT_SESSION_NAME, sessionId,
      userId: DEFAULT_USER_ID, channel: DEFAULT_CHANNEL, messages: [], meta: {},
    };
  }

  private getLocalSession(sessionId: string): IAgentScopeRuntimeWebUISession {
    const local = this.sessionList.find((s) => s.id === sessionId);
    if (local) { this.updateWindowVariables(local as ExtendedSession); return local; }
    return this.createEmptySession(sessionId);
  }

  getRealIdForSession(sessionId: string): string | null {
    return this.findSessionByAnyId(sessionId)?.realId ?? null;
  }

  hasLiveMessagesForSession(sessionId?: string | null): boolean {
    return hasLiveMessages(this.findSessionByAnyId(sessionId)?.messages);
  }

  // 将平台 Session 转为组件期望的 ExtendedSession
  // 平台用数字 DB id，这里用 String(id) 作为 id 和 sessionId
  private platformSessionToExtended(s: {
    id: number;
    title?: string | null;
    copaw_session_id?: string | null;
    copaw_user_id?: string;
    session_source_type?: string;
    is_channel_fixed?: boolean;
    channel_enabled?: boolean;
    created_at?: string;
  }): ExtendedSession {
    const strId = String(s.id);

    // IM 会话名称加渠道前缀
    const channelNames: Record<string, string> = { feishu: '飞书', wecom: '企微', dingtalk: '钉钉' };
    let name = s.title || DEFAULT_SESSION_NAME;
    if (s.is_channel_fixed && s.session_source_type) {
      const chLabel = channelNames[s.session_source_type] || s.session_source_type;
      name = `[${chLabel}] ${s.title || '会话'}`;
    }

    return {
      id: strId,
      name,
      sessionId: strId,   // window.currentSessionId 会被设为此值，customFetch 用此值找后端 session
      userId: s.copaw_user_id || `platform_user_${s.id}`,
      channel: s.session_source_type === 'web' ? DEFAULT_CHANNEL : (s.session_source_type || DEFAULT_CHANNEL),
      messages: [],
      createdAt: s.created_at ?? null,
      meta: {
        isChannelFixed: s.is_channel_fixed || false,
        channelEnabled: s.channel_enabled !== false,
        sourceType: s.session_source_type || 'web',
      },
    };
  }

  // 背景解析 tempId → realId（将 timestamp session 和后端 session 对应）
  private resolveRealIdInBackground(tempId: string): void {
    if (this.resolvingSessionIds.has(tempId)) return;
    this.resolvingSessionIds.add(tempId);
    void this.getSessionList()
      .then(() => {
        const found = this.findSessionByAnyId(tempId) as ExtendedSession | null;
        if (found?.realId) this.onSessionIdResolved?.(tempId, found.realId);
      })
      .finally(() => this.resolvingSessionIds.delete(tempId));
  }

  // 立即同步 realId 到 sessionList
  private syncRealId(tempId: string, realId: string): void {
    const index = this.findSessionIndexByAnyId(tempId);
    if (index >= 0) {
      const session = this.sessionList[index] as ExtendedSession;
      session.realId = realId;
      console.log('[syncRealId] Synced:', tempId, '→', realId);
    }
    // 清除缓存，强制下次 getSessionList 重新获取
    this.sessionListRequest = null;
    if (window.currentSessionId === tempId) {
      this.emitCurrentSessionChanged(true);
    }
  }

  // ── IAgentScopeRuntimeWebUISessionAPI ─────────────────────────────

  async getSessionList(): Promise<IAgentScopeRuntimeWebUISession[]> {
    if (this.sessionListRequest) return this.sessionListRequest;

    this.sessionListRequest = (async () => {
      try {
        const previousSessions = [...this.sessionList] as ExtendedSession[];
        const platformSessions = await workspacesApi.listSessions(this.workspaceId);
        const newList = platformSessions
          .map((s) => this.platformSessionToExtended(s))
          .reverse();

        // 合并：保留内存中的 realId 映射和 messages
        const merged = newList.map((s) => {
          const existing = previousSessions.find(
            (e) => e.sessionId === s.sessionId || e.id === s.id || e.realId === s.id,
          ) as ExtendedSession | undefined;
          if (!existing) return s;
          return {
            ...s,
            id: existing.realId ? existing.id : s.id,
            name: existing.name && existing.name !== DEFAULT_SESSION_NAME ? existing.name : s.name,
            messages: hasMessages(existing.messages) ? existing.messages : s.messages,
            meta: Object.keys(existing.meta || {}).length > 0 ? existing.meta : s.meta,
            realId: existing.realId || s.id,
          } as ExtendedSession;
        });

        // 保留还没同步到后端的本地临时 session
        const preserved = previousSessions.filter((s) => {
          // 不是 timestamp ID，跳过
          if (!isLocalTimestamp(s.id)) return false;
          // 已经解析到 realId，说明后端已有，跳过
          if (s.realId) return false;
          // 检查后端是否已经有这个会话（通过 sessionId 匹配）
          const existsInBackend = merged.some((m) => m.id === s.id || m.sessionId === s.sessionId);
          return !existsInBackend;
        });

        const sortedMerged = [...merged].sort((a, b) => {
          const aIsIM = !!a.meta?.isChannelFixed;
          const bIsIM = !!b.meta?.isChannelFixed;
          if (aIsIM && !bIsIM) return -1;
          if (!aIsIM && bIsIM) return 1;
          const aTime = a.createdAt ? new Date(a.createdAt).getTime() : 0;
          const bTime = b.createdAt ? new Date(b.createdAt).getTime() : 0;
          return bTime - aTime;
        });

        this.sessionList = [...preserved, ...sortedMerged];
        return [...this.sessionList];
      } finally {
        this.sessionListRequest = null;
      }
    })();

    return this.sessionListRequest;
  }

  async getSession(sessionId: string): Promise<IAgentScopeRuntimeWebUISession> {
    const existing = this.sessionRequests.get(sessionId);
    if (existing) return existing;

    const req = this._doGetSession(sessionId);
    this.sessionRequests.set(sessionId, req);
    try { return await req; } finally { this.sessionRequests.delete(sessionId); }
  }

  /** 拉取后端历史；CoPaw/网关失败时不抛错，避免聊天组件 useAsyncEffect 崩溃白屏 */
  private async safeLoadHistoryMessages(platformId: number): Promise<{ messages: IAgentScopeRuntimeWebUIMessage[]; generating: boolean }> {
    try {
      const history = await chatApi.getHistory(platformId);
      return {
        messages: convertMessages((history.messages || []) as BackendMsg[]),
        generating: history.status === 'running',
      };
    } catch (e) {
      console.error('[PlatformSessionApi] getHistory failed, session_id=', platformId, e);
      return { messages: [], generating: false };
    }
  }

  private async _doGetSession(sessionId: string): Promise<IAgentScopeRuntimeWebUISession> {
    // 本地 timestamp session（新建还没发消息）
    if (isLocalTimestamp(sessionId)) {
      const fromList = this.sessionList.find((s) => s.id === sessionId) as ExtendedSession | undefined;
      if (fromList && hasMessages(fromList.messages)) {
        this.updateWindowVariables(fromList);
        return fromList;
      }
      if (fromList?.realId) {
        // 已解析到真实 ID，从后端加载历史
        const platformId = Number(fromList.realId);
        const { messages: remote, generating } = await this.safeLoadHistoryMessages(platformId);
        if (shouldPreferLocalMessages(fromList.messages, remote)) {
          this.updateWindowVariables(fromList);
          return fromList;
        }
        const session: ExtendedSession = {
          ...fromList, messages: remote, generating,
        };
        const idx = this.findSessionIndexByAnyId(sessionId);
        if (idx >= 0) this.sessionList[idx] = session;
        this.updateWindowVariables(session);
        return session;
      }
      return this.getLocalSession(sessionId);
    }

    // 无效 session
    if (!sessionId || sessionId === 'undefined' || sessionId === 'null') {
      return this.createEmptySession(String(Date.now()));
    }

    // 普通后端 session（数字字符串）
    const fromList = this.sessionList.find((s) => s.id === sessionId) as ExtendedSession | undefined;
    if (fromList && hasMessages(fromList.messages)) {
      this.updateWindowVariables(fromList);
      return fromList;
    }

    const platformId = Number(sessionId);
    if (!isNaN(platformId)) {
      const { messages: remote, generating } = await this.safeLoadHistoryMessages(platformId);
      if (fromList && shouldPreferLocalMessages(fromList.messages, remote)) {
        this.updateWindowVariables(fromList);
        return fromList;
      }
      const session: ExtendedSession = {
        ...(fromList || { id: sessionId, name: sessionId, meta: {} }),
        sessionId,
        userId: fromList?.userId || DEFAULT_USER_ID,
        channel: fromList?.channel || DEFAULT_CHANNEL,
        messages: remote,
        generating,
      };
      const idx = this.findSessionIndexByAnyId(sessionId);
      if (idx >= 0) this.sessionList[idx] = session;
      else this.sessionList.unshift(session);
      this.updateWindowVariables(session);
      return session;
    }

    return this.getLocalSession(sessionId);
  }

  async createSession(session: Partial<IAgentScopeRuntimeWebUISession>): Promise<IAgentScopeRuntimeWebUISession[]> {
    // 关键：直接修改传入的 session.id（与 CoPaw 完全一致）
    // 组件库通过这个引用获取新创建的 session ID，否则每次发消息都会重新调用 createSession
    session.id = String(Date.now());

    const extended: ExtendedSession = {
      ...session,
      name: session.name || DEFAULT_SESSION_NAME,
      messages: session.messages ?? [],
      sessionId: session.id,
      userId: DEFAULT_USER_ID,
      channel: DEFAULT_CHANNEL,
      meta: {},
    } as ExtendedSession;
    this.updateWindowVariables(extended);

    // 添加到会话列表，避免后续 updateSession 时重复创建
    this.sessionList.unshift(extended);

    // 立即在后台预创建后端 session，避免首次发消息时阻塞
    const tempId = session.id;
    const promise = workspacesApi.createSession(this.workspaceId)
      .then((newSession) => {
        const realId = String(newSession.id);
        // 独立存储 realId，不依赖 sessionList（防止 sessionList 被替换后丢失）
        this.resolvedRealIds.set(tempId, realId);
        this.syncRealId(tempId, realId);
        this.onSessionIdResolved?.(tempId, realId);
        return newSession.id as number;
      })
      .catch(() => null)
      .finally(() => this.pendingBackendSessions.delete(tempId));
    this.pendingBackendSessions.set(tempId, promise);

    return [...this.sessionList];
  }

  // 供 customFetch 调用：等待预创建的后端 session ID
  async awaitBackendSessionId(tempId: string): Promise<number | null> {
    const pending = this.pendingBackendSessions.get(tempId);
    if (pending) return pending;

    // .finally() 可能已清理 pendingBackendSessions，但 .then() 中已存入 resolvedRealIds
    const realId = this.resolvedRealIds.get(tempId);
    if (realId) {
      this.resolvedRealIds.delete(tempId);
      return Number(realId);
    }

    // 兜底：预创建未命中时直接创建
    try {
      const newSession = await workspacesApi.createSession(this.workspaceId);
      const newRealId = String(newSession.id);
      this.resolvedRealIds.set(tempId, newRealId);
      this.syncRealId(tempId, newRealId);
      this.onSessionIdResolved?.(tempId, newRealId);
      return newSession.id;
    } catch {
      return null;
    }
  }

  async updateSession(session: Partial<IAgentScopeRuntimeWebUISession>): Promise<IAgentScopeRuntimeWebUISession[]> {
    if (!session.id) return [...this.sessionList];
    const index = this.findSessionIndexByAnyId(session.id);
    if (index > -1) {
      const existing = this.sessionList[index] as ExtendedSession;
      this.sessionList[index] = {
        ...existing,
        ...session,
        id: existing.id,
        sessionId: existing.sessionId || session.id,
        userId: existing.userId || window.currentUserId || DEFAULT_USER_ID,
        channel: existing.channel || window.currentChannel || DEFAULT_CHANNEL,
        messages: (session as any).messages ?? existing.messages,
        meta: existing.meta || {},
      } as ExtendedSession;
      // timestamp session 还没解析，触发背景解析
      if (isLocalTimestamp(existing.id) && !existing.realId) {
        this.resolveRealIdInBackground(existing.id);
      }
    } else {
      // 找不到会话，可能是真实 ID 还没同步，触发刷新
      console.log('[updateSession] Session not found, triggering refresh:', session.id);
      void this.getSessionList();
    }
    return [...this.sessionList];
  }

  async removeSession(session: Partial<IAgentScopeRuntimeWebUISession>): Promise<IAgentScopeRuntimeWebUISession[]> {
    if (!session.id) return [...this.sessionList];
    const { id: sessionId } = session;
    const existing = this.findSessionByAnyId(sessionId);

    // 启用的 IM 固定会话不能删除，静默忽略
    if (existing?.meta?.isChannelFixed && existing?.meta?.channelEnabled) {
      console.log('[removeSession] IM session cannot be deleted:', sessionId);
      return [...this.sessionList];
    }

    const deleteId = existing?.realId ?? (isLocalTimestamp(sessionId) ? null : sessionId);

    // 调用后端删除
    if (deleteId) {
      const platformId = Number(deleteId);
      if (!isNaN(platformId)) {
        try {
          await chatApi.deleteSession(platformId);
        } catch (e) {
          console.error('[removeSession] Backend delete failed:', e);
          // 继续执行本地删除
        }
      }
    }

    // 从本地列表移除
    this.sessionList = this.sessionList.filter((s) => s.id !== sessionId);

    // 如果删除的是当前会话，清除 window 变量
    if (window.currentSessionId === sessionId || window.currentSessionId === existing?.realId) {
      window.currentSessionId = undefined;
      window.currentUserId = undefined;
      window.currentChannel = undefined;
      this.lastNotifiedWindowSessionId = undefined;
      this.emitCurrentSessionChanged(true);
    }

    // 触发回调
    try {
      this.onSessionRemoved?.(existing?.realId ?? sessionId);
    } catch (e) {
      console.error('[removeSession] onSessionRemoved callback error:', e);
    }

    return [...this.sessionList];
  }
}
