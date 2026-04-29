import { useEffect, useRef } from 'react';
import type { IAgentScopeRuntimeWebUIRef } from '@agentscope-ai/chat';
import { chatApi } from '@/api/modules/user/chat';
import { convertMessages, type BackendMsg } from '@/pages/user/Chat/sessionApi';

const RECOVERY_INTERVAL = 10_000;

/**
 * 兜底恢复：SSE 流意外断开后，轮询后端状态并更新卡住的消息。
 * 仅在任务已完成但 UI 仍显示 generating 时介入，不干预正常流式过程。
 */
export function useStreamRecovery(
  chatRef: React.RefObject<IAgentScopeRuntimeWebUIRef | null>,
  platformIdRef: React.RefObject<number | null>,
) {
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    timerRef.current = setInterval(async () => {
      const platformId = platformIdRef.current;
      if (!platformId) return;

      const messages = chatRef.current?.messages?.getMessages?.() || [];
      const stuck = [...messages].reverse().find(
        (m: any) => m.role === 'assistant' && m.msgStatus === 'generating',
      );
      if (!stuck) return;

      try {
        const history = await chatApi.getHistory(platformId);
        if (history.status === 'running') return;

        const converted = convertMessages((history.messages || []) as BackendMsg[]);
        const lastAssistant = [...converted].reverse().find(
          (m: any) => m.role === 'assistant',
        );
        if (lastAssistant) {
          chatRef.current?.messages?.updateMessage?.({
            ...lastAssistant,
            id: stuck.id,
            msgStatus: 'finished',
          } as any);
        }
      } catch {
        // 网络错误静默忽略，下次重试
      }
    }, RECOVERY_INTERVAL);

    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [chatRef, platformIdRef]);
}
