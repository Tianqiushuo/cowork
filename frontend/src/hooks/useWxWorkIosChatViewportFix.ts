import { type RefObject, useEffect } from 'react';
import { isIOSUserAgent, isWxWorkClient } from '@/utils/inAppBrowserEnv';

const ROOT_CLASS = 'dc-wxwork-ios-chat';

/**
 * 企微 iOS WebView：键盘弹出时常不缩小 layout viewport，100dvh 仍偏大，
 * 导致输入框与消息区滚动错位。用 visualViewport 高度约束壳层，并锁 html 避免整页跟滚。
 */
export function useWxWorkIosChatViewportFix(
  enabled: boolean,
  shellRef: RefObject<HTMLElement | null>,
) {
  useEffect(() => {
    if (!enabled || typeof window === 'undefined') return;
    if (!isWxWorkClient() || !isIOSUserAgent()) return;

    const html = document.documentElement;
    html.classList.add(ROOT_CLASS);

    const vv = window.visualViewport;
    const sync = () => {
      const el = shellRef.current;
      if (!el || !vv) return;
      const h = Math.max(1, Math.round(vv.height));
      el.style.height = `${h}px`;
      el.style.maxHeight = `${h}px`;
    };

    if (vv) {
      sync();
      vv.addEventListener('resize', sync);
      vv.addEventListener('scroll', sync);
    }

    return () => {
      html.classList.remove(ROOT_CLASS);
      if (vv) {
        vv.removeEventListener('resize', sync);
        vv.removeEventListener('scroll', sync);
      }
      const el = shellRef.current;
      if (el) {
        el.style.height = '';
        el.style.maxHeight = '';
      }
    };
  }, [enabled, shellRef]);
}
