import { Navigate, Outlet } from 'react-router-dom';
import { useAuthStore } from '@/stores/authStore';

interface RoleGuardProps {
  roles: string[];
}

export default function RoleGuard({ roles }: RoleGuardProps) {
  const user = useAuthStore((s) => s.user);

  if (!user) {
    return null; // 等待 AuthGuard 加载用户信息
  }

  if (!roles.includes(user.role)) {
    return <Navigate to="/user/plaza" replace />;
  }

  return <Outlet />;
}
