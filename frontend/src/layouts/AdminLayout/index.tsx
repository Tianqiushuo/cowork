import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { Layout, Menu, Button, Dropdown, Typography } from 'antd';
import { useTranslation } from 'react-i18next';
import { useAuthStore } from '@/stores/authStore';
import { getIdtLoginTo } from '@/api/request';
import { useAppStore } from '@/stores/appStore';
import {
  AppstoreOutlined,
  UserOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  DashboardOutlined,
  ToolOutlined,
  ApiOutlined,
  SafetyOutlined,
  TeamOutlined,
  ApartmentOutlined,
  RobotOutlined,
  AuditOutlined,
  FileSearchOutlined,
} from '@ant-design/icons';

const { Sider, Header, Content } = Layout;

export default function AdminLayout() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const user = useAuthStore((s) => s.user);
  const clearAuth = useAuthStore((s) => s.clearAuth);
  const { sidebarCollapsed, toggleSidebar } = useAppStore();

  const menuItems = [
    { key: '/admin/dashboard', icon: <DashboardOutlined />, label: t('admin.dashboard') },
    { key: 'assets', icon: <AppstoreOutlined />, label: '模板与资产', children: [
      { key: '/admin/templates', label: t('admin.templates') },
      { key: '/admin/skills', icon: <ToolOutlined />, label: t('admin.skills') },
      { key: '/admin/mcps', icon: <ApiOutlined />, label: t('admin.mcps') },
    ]},
    { key: 'org', icon: <TeamOutlined />, label: '组织管理', children: [
      { key: '/admin/users', label: t('admin.users') },
      { key: '/admin/departments', icon: <ApartmentOutlined />, label: t('admin.departments') },
    ]},
    { key: '/admin/models', icon: <RobotOutlined />, label: t('admin.models') },
    { key: '/admin/reviews', icon: <AuditOutlined />, label: t('admin.reviews') },
  ];

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider width={275} collapsedWidth={80} collapsed={sidebarCollapsed} theme="light"
        style={{ borderRight: '1px solid #f0f0f0' }}>
        <div style={{ padding: '16px 24px', borderBottom: '1px solid #f0f0f0' }}>
          <Typography.Title level={5} style={{ margin: 0 }}>
            {sidebarCollapsed ? 'DC' : t('app_name')}
          </Typography.Title>
        </div>
        <Menu
          mode="inline"
          selectedKeys={[location.pathname]}
          items={menuItems}
          onClick={({ key }) => navigate(key)}
          style={{ borderRight: 'none' }}
        />
      </Sider>
      <Layout>
        <Header style={{ background: '#fff', padding: '0 24px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid #f0f0f0' }}>
          <Button type="text" icon={sidebarCollapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />} onClick={toggleSidebar} />
          <Dropdown menu={{
            items: [
              { key: 'user-portal', icon: <AppstoreOutlined />, label: '员工端', onClick: () => navigate('/user/plaza') },
              { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', onClick: () => { clearAuth(); localStorage.removeItem('dc-auth-storage'); window.location.assign(getIdtLoginTo()); } },
            ],
          }}>
            <Button type="text" icon={<UserOutlined />}>{user?.name}</Button>
          </Dropdown>
        </Header>
        <Content style={{ padding: 24, background: '#f5f5f5' }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
