import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { Layout, Menu, Button, Dropdown } from 'antd';
import { useTranslation } from 'react-i18next';
import { useAuthStore } from '@/stores/authStore';
import { getIdtLoginTo } from '@/api/request';
import { UserOutlined, LogoutOutlined, SettingOutlined } from '@ant-design/icons';

const { Header, Content } = Layout;

export default function UserLayout() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const user = useAuthStore((s) => s.user);
  const clearAuth = useAuthStore((s) => s.clearAuth);

  const navItems = [
    { key: '/user/plaza', label: t('nav.plaza') },
    { key: '/user/workspaces', label: t('nav.workspaces') },
    { key: '/user/assets', label: t('nav.assets') },
    { key: '/user/reviews', label: t('nav.reviews') },
  ];

  const dropdownItems = [
    ...(user?.role === 'admin' ? [{ key: 'admin', icon: <SettingOutlined />, label: '管理后台', onClick: () => navigate('/admin/dashboard') }] : []),
    { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', onClick: () => { clearAuth(); localStorage.removeItem('dc-auth-storage'); window.location.assign(getIdtLoginTo()); } },
  ];

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Header style={{ background: '#fff', display: 'flex', alignItems: 'center', padding: '0 24px', borderBottom: '1px solid #f0f0f0' }}>
        <div style={{ fontSize: 18, fontWeight: 600, marginRight: 48, cursor: 'pointer' }} onClick={() => navigate('/user/plaza')}>
          {t('app_name')}
        </div>
        <Menu
          mode="horizontal"
          selectedKeys={[location.pathname]}
          items={navItems}
          onClick={({ key }) => navigate(key)}
          style={{ flex: 1, borderBottom: 'none' }}
        />
        <Dropdown menu={{ items: dropdownItems }}>
          <Button type="text" icon={<UserOutlined />}>{user?.name}</Button>
        </Dropdown>
      </Header>
      <Content style={{ padding: 24, background: '#f5f5f5' }}>
        <Outlet />
      </Content>
    </Layout>
  );
}
