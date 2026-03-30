import { useEffect, useState } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { Spin } from 'antd';
import { useAuthStore } from '@/stores/authStore';
import { authApi } from '@/api/modules/auth';

export default function AuthGuard() {
  const { isAuthenticated, user, setUser } = useAuthStore();
  const [loading, setLoading] = useState(!user && isAuthenticated);
  const location = useLocation();

  useEffect(() => {
    if (isAuthenticated && !user) {
      authApi.getMe()
        .then(setUser)
        .catch(() => useAuthStore.getState().clearAuth())
        .finally(() => setLoading(false));
    }
  }, [isAuthenticated, user, setUser]);

  if (!isAuthenticated) {
    const isAdminPath = location.pathname.startsWith('/admin');
    const loginPath = isAdminPath ? '/admin/login' : '/login';
    return <Navigate to={`${loginPath}?redirect=${encodeURIComponent(location.pathname)}`} replace />;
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
