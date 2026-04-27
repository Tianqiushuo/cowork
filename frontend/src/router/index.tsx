import { Routes, Route, Navigate } from 'react-router-dom';
import { useAuthStore } from '@/stores/authStore';
import AuthGuard from './guards/AuthGuard';
import RoleGuard from './guards/RoleGuard';
import SharedLayout from '@/layouts/SharedLayout';
import AdminLayout from '@/layouts/AdminLayout';
import UserLayout from '@/layouts/UserLayout';
import ChatLayout from '@/layouts/ChatLayout';
import WorkspaceLayout from '@/layouts/WorkspaceLayout';
import LoginPage from '@/pages/Login';
import AdminLoginPage from '@/pages/AdminLogin';
// Admin pages
import DashboardPage from '@/pages/admin/Dashboard';
import TemplatesList from '@/pages/admin/Templates';
import TemplateEditor from '@/pages/admin/Templates/TemplateEditor';
import SkillsPage from '@/pages/admin/Skills';
import MCPsPage from '@/pages/admin/MCPs';
import UsersPage from '@/pages/admin/Users';
import DepartmentsPage from '@/pages/admin/Departments';
import ModelsPage from '@/pages/admin/Models';
import ReviewsPage from '@/pages/admin/Reviews';
import AuditLogsPage from '@/pages/admin/AuditLogs';
// User pages
import PlazaPage from '@/pages/user/Plaza';
import ChatPage from '@/pages/user/Chat';
import WorkspacesPage from '@/pages/user/Workspaces';
import MyAssetsPage from '@/pages/user/MyAssets';
import UserReviewsPage from '@/pages/user/Reviews';
// Workspace detail pages (CoPaw-style sidebar)
import WorkspaceChatPage from '@/pages/user/WorkspaceDetail/ChatPage';
import WorkspaceSkillsPage from '@/pages/user/WorkspaceDetail/SkillsPage';
import WorkspaceMcpsPage from '@/pages/user/WorkspaceDetail/McpsPage';
import WorkspaceChannelsPage from '@/pages/user/WorkspaceDetail/WorkspaceChannelsPage';
import WorkspaceConfigPage from '@/pages/user/WorkspaceDetail/ConfigPage';
import WorkspaceMemoryPage from '@/pages/user/WorkspaceDetail/MemoryPage';
import WorkspaceModelsPage from '@/pages/user/WorkspaceDetail/ModelsPage';
import WorkspaceSessionsPage from '@/pages/user/WorkspaceDetail/SessionsPage';
import WorkspaceFilesPage from '@/pages/user/WorkspaceDetail/WorkspaceFilesPage';
import CronsPage from '@/pages/user/WorkspaceDetail/CronsPage';
import WorkspaceBasicInfoPage from '@/pages/user/WorkspaceDetail/WorkspaceBasicInfoPage';
import QwBindResult from '@/pages/QwBindResult';

function RoleRedirect() {
  const user = useAuthStore((s) => s.user);
  // AuthGuard 已保证有 user 才进子路由；此处再兜底，避免竞态下跳转丢 SSO query
  if (!user) return null;
  return <Navigate to="/user/plaza" replace />;
}

export default function AppRoutes() {
  return (
    <Routes>
      {/* Public */}
      <Route element={<SharedLayout />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/admin/login" element={<AdminLoginPage />} />
      </Route>

      {/* Authenticated */}
      <Route element={<AuthGuard />}>
        <Route path="/" element={<RoleRedirect />} />
        <Route path="/user/qw-bindresult" element={<QwBindResult />} />

        {/* Admin */}
        <Route element={<RoleGuard roles={['admin']} />}>
          <Route element={<AdminLayout />}>
            <Route path="/admin/dashboard" element={<DashboardPage />} />
            <Route path="/admin/templates" element={<TemplatesList />} />
            <Route path="/admin/templates/:id/edit" element={<TemplateEditor />} />
            <Route path="/admin/skills" element={<SkillsPage />} />
            <Route path="/admin/mcps" element={<MCPsPage />} />
            <Route path="/admin/users" element={<UsersPage />} />
            <Route path="/admin/departments" element={<DepartmentsPage />} />
            <Route path="/admin/models" element={<ModelsPage />} />
            <Route path="/admin/reviews" element={<ReviewsPage />} />
          </Route>
        </Route>

        {/* User (admin can also access) */}
        <Route element={<RoleGuard roles={['user', 'admin']} />}>
          <Route element={<UserLayout />}>
            <Route path="/user/plaza" element={<PlazaPage />} />
            <Route path="/user/workspaces" element={<WorkspacesPage />} />
            <Route path="/user/assets" element={<MyAssetsPage />} />
            <Route path="/user/reviews" element={<UserReviewsPage />} />
          </Route>

          {/* 广场聊天 — template_direct；桌面端左侧仅「聊天」菜单，移动端全屏 */}
          <Route element={<ChatLayout />}>
            <Route path="/user/chat/:workspaceId" element={<ChatPage />} />
          </Route>

          {/* 工作区详情 — personal_instance，CoPaw 风格侧边栏 */}
          <Route element={<WorkspaceLayout />}>
            <Route path="/user/workspaces/:id/chat" element={<WorkspaceChatPage />} />
            <Route path="/user/workspaces/:id/basic" element={<WorkspaceBasicInfoPage />} />
            <Route path="/user/workspaces/:id/workspace" element={<WorkspaceFilesPage />} />
            <Route path="/user/workspaces/:id/skills" element={<WorkspaceSkillsPage />} />
            <Route path="/user/workspaces/:id/mcps" element={<WorkspaceMcpsPage />} />
            <Route path="/user/workspaces/:id/channels" element={<WorkspaceChannelsPage />} />
            <Route path="/user/workspaces/:id/config" element={<WorkspaceConfigPage />} />
            <Route path="/user/workspaces/:id/crons" element={<CronsPage />} />
            <Route path="/user/workspaces/:id/memory" element={<WorkspaceMemoryPage />} />
            <Route path="/user/workspaces/:id/models" element={<WorkspaceModelsPage />} />
            <Route path="/user/workspaces/:id/sessions" element={<WorkspaceSessionsPage />} />
          </Route>
        </Route>
      </Route>

      {/* Fallback */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
