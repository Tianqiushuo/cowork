import { message } from 'antd';
import type { NavigateFunction } from 'react-router-dom';
import { ApiError } from '@/api/request';

const TIP = '会话异常，即将跳转到首页。。。';
const REDIRECT_MS = 2000;

/** 后端对工作区不存在或无访问权统一返回 40400 */
export function isWorkspaceNotFoundError(err: unknown): boolean {
  return err instanceof ApiError && err.code === 40400;
}

/** @returns 取消即将执行的跳转（用于 effect cleanup） */
export function notifyWorkspaceAccessDeniedAndGoHome(
  navigate: NavigateFunction,
): () => void {
  message.warning(TIP, REDIRECT_MS / 1000);
  const id = window.setTimeout(() => {
    navigate('/', { replace: true });
  }, REDIRECT_MS);
  return () => window.clearTimeout(id);
}
