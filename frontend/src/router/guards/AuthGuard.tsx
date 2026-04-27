import { useEffect, useMemo, useRef, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Spin } from 'antd';
import { useAuthStore } from '@/stores/authStore';
import { authApi } from '@/api/modules/auth';
import { getIdtLoginTo } from '@/api/request';

/** StrictMode 开发态会双挂载，ref 会重置；用模块变量保证只 assign 一次 */
let idtBrowserRedirectScheduled = false;

export default function AuthGuard() {
  const { isAuthenticated, user, setUser, setTokens, clearAuth } = useAuthStore();
  const [loading, setLoading] = useState(!user && isAuthenticated);
  const [ssoBooting, setSsoBooting] = useState(false);
  /** persist 异步从 localStorage 恢复前若已 setTokens，merge 会用旧持久化状态覆盖 URL 里的新 token，须等 hydration 结束再跑 SSO */
  const [storageReady, setStorageReady] = useState(() => useAuthStore.persist.hasHydrated());
  const ssoStarted = useRef(false);
  const location = useLocation();
  const navigate = useNavigate();

  const tokenFromQuery = useMemo(() => {
    const q = new URLSearchParams(location.search);
    const access = q.get('access_token') || q.get('accessToken');
    const refresh = q.get('refresh_token') || q.get('refreshToken');
    return access && refresh ? { access, refresh } : null;
  }, [location.search]);

  // 检测 URL 中的 qw_token，存入 sessionStorage 以穿越 IDTrust 登录流程
  useEffect(() => {
    const q = new URLSearchParams(location.search);
    const qwToken = q.get('qw_token');
    if (qwToken) {
      sessionStorage.setItem('pending_qw_token', qwToken);
    }
  }, [location.search]);

  useEffect(() => {
    if (useAuthStore.persist.hasHydrated()) {
      setStorageReady(true);
      return;
    }
    return useAuthStore.persist.onFinishHydration(() => setStorageReady(true));
  }, []);

  useEffect(() => {
    // URL 带 token 时优先走 SSO（即使本地 persist 里还是旧登录态也覆盖）
    if (!storageReady || !tokenFromQuery || ssoStarted.current) return;
    ssoStarted.current = true;
    setSsoBooting(true);
    setLoading(true);
    setTokens(tokenFromQuery.access, tokenFromQuery.refresh);
    authApi
      .getMeWithAccessToken(tokenFromQuery.access)
      .then(async (u) => {
        setUser(u);
        const pendingQwToken = sessionStorage.getItem('pending_qw_token');
        if (pendingQwToken) {
          sessionStorage.removeItem('pending_qw_token');
          try {
            await authApi.bindQwToken(pendingQwToken);
          } catch { /* 绑定失败不阻塞登录 */ }
          navigate('/user/qw-bindresult', { replace: true });
        } else {
          navigate(
            { pathname: location.pathname || '/', search: '', hash: location.hash || undefined },
            { replace: true },
          );
        }
      })
      .catch(() => {
        clearAuth();
        ssoStarted.current = false;
        navigate(
          { pathname: location.pathname || '/', search: '', hash: location.hash || undefined },
          { replace: true },
        );
      })
      .finally(() => {
        setLoading(false);
        setSsoBooting(false);
      });
  }, [
    storageReady,
    tokenFromQuery,
    setTokens,
    setUser,
    clearAuth,
    location.pathname,
    location.hash,
    navigate,
  ]);

  useEffect(() => {
    if (tokenFromQuery) return;
    if (isAuthenticated && !user && !ssoBooting) {
      authApi.getMe()
        .then(setUser)
        .catch(() => useAuthStore.getState().clearAuth())
        .finally(() => setLoading(false));
    }
  }, [isAuthenticated, user, setUser, ssoBooting, tokenFromQuery]);

  useEffect(() => {
    if (isAuthenticated) {
      idtBrowserRedirectScheduled = false;
    }
  }, [isAuthenticated]);

  useEffect(() => {
    // getIdtLoginTo() 指向后端 API，不能用 <Navigate>（会走 SPA 路由 → * 回 / → 无限重定向）
    if (!storageReady || isAuthenticated || tokenFromQuery) return;
    if (idtBrowserRedirectScheduled) return;
    idtBrowserRedirectScheduled = true;
    window.location.assign(getIdtLoginTo());
  }, [storageReady, isAuthenticated, tokenFromQuery]);

  // 已登录用户直接带 qw_token 访问：绑定后跳转成功页
  const qwBindHandled = useRef(false);
  useEffect(() => {
    if (!user || qwBindHandled.current) return;
    const pendingQwToken = sessionStorage.getItem('pending_qw_token');
    if (!pendingQwToken) return;
    qwBindHandled.current = true;
    sessionStorage.removeItem('pending_qw_token');
    authApi.bindQwToken(pendingQwToken)
      .catch(() => { /* 绑定失败不阻塞 */ })
      .finally(() => navigate('/user/qw-bindresult', { replace: true }));
  }, [user, navigate]);

  if (!storageReady) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
        <Spin size="large" />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
        <Spin size="large" />
      </div>
    );
  }

  // 已登录但尚未拉到 user（含 URL 带 token 的 SSO）：禁止先渲染 / → RoleRedirect 跳到 /user/plaza 弄丢 query
  if (!user) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
        <Spin size="large" />
      </div>
    );
  }

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
        <Spin size="large" />
      </div>
    );
  }

  return <Outlet />;
}
