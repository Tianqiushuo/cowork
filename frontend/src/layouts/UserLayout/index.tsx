import { useState } from 'react';
import type { CSSProperties } from 'react';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { Layout, Menu, Button, Dropdown, Drawer, Grid } from 'antd';
import { useTranslation } from 'react-i18next';
import { useAuthStore } from '@/stores/authStore';
import { getIdtLoginTo } from '@/api/request';
import { UserOutlined, LogoutOutlined, SettingOutlined, MenuOutlined } from '@ant-design/icons';

const { Header, Content } = Layout;

export default function UserLayout() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const screens = Grid.useBreakpoint();
  /** md 未就绪时先按桌面展示，避免首屏误判为移动端 */
  const isMobileNav = screens.md === false;
  const [drawerOpen, setDrawerOpen] = useState(false);
  const user = useAuthStore((s) => s.user);
  const clearAuth = useAuthStore((s) => s.clearAuth);

  const navItems = [
    { key: '/user/plaza', label: t('nav.plaza') },
    { key: '/user/workspaces', label: t('nav.workspaces') },
    { key: '/user/assets', label: t('nav.assets') },
    { key: '/user/reviews', label: t('nav.reviews') },
  ];

  const goNav = (key: string) => {
    navigate(key);
    setDrawerOpen(false);
  };

  const dropdownItems = [
    ...(user?.role === 'admin' ? [{ key: 'admin', icon: <SettingOutlined />, label: '管理后台', onClick: () => navigate('/admin/dashboard') }] : []),
    { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', onClick: () => { clearAuth(); localStorage.removeItem('dc-auth-storage'); window.location.assign(getIdtLoginTo()); } },
  ];

  const headerStyle: CSSProperties = {
    background: '#fff',
    display: 'flex',
    alignItems: 'center',
    padding: `0 var(--dc-header-pad-x, 24px)`,
    borderBottom: '1px solid #f0f0f0',
    gap: 8,
    position: 'sticky',
    top: 0,
    zIndex: 100,
  };

  const contentStyle: CSSProperties = {
    padding: `var(--dc-content-pad-y, 24px) var(--dc-content-pad-x, 24px)`,
    paddingBottom: `calc(var(--dc-content-pad-y, 24px) + var(--dc-safe-bottom, 0px))`,
    background: 'transparent',
    backgroundImage: 'url(/static/sundray-portal/cowork/20260303/tmpw2z3v2kp_20260303091749.png)',
    backgroundSize: 'cover',
    backgroundPosition: 'center',
    backgroundAttachment: 'fixed',
    minHeight: 'calc(100vh - 64px)',
  };

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Header style={headerStyle}>
        {isMobileNav && (
          <Button
            type="text"
            icon={<MenuOutlined />}
            aria-label="menu"
            onClick={() => setDrawerOpen(true)}
          />
        )}
        <div
          style={{
            fontSize: 'clamp(1rem, 3.5vw, 1.125rem)',
            fontWeight: 600,
            marginRight: isMobileNav ? 8 : 48,
            cursor: 'pointer',
            flexShrink: 0,
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            maxWidth: isMobileNav ? '42vw' : 'none',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
          onClick={() => navigate('/user/plaza')}
        >
          <div
            aria-hidden
            style={{
              width: isMobileNav ? 36 : 40,
              height: isMobileNav ? 36 : 40,
              flexShrink: 0,
              backgroundImage: 'url(https://prm.epass.sundray.com/img/sun_logo.0e5960b7.png)',
              backgroundSize: 'cover',
              backgroundPosition: 'center',
              backgroundPositionX: 0,
              backgroundRepeat: 'no-repeat',
            }}
          />
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {t('app_name')}
          </span>
        </div>
        {!isMobileNav && (
          <Menu
            mode="horizontal"
            selectedKeys={[location.pathname]}
            items={navItems}
            onClick={({ key }) => navigate(key)}
            style={{ flex: 1, minWidth: 0, borderBottom: 'none' }}
          />
        )}
        <div style={{ marginLeft: 'auto', flexShrink: 0 }}>
          <Dropdown menu={{ items: dropdownItems }} trigger={['click']}>
            <Button type="text" icon={<UserOutlined />} style={{ maxWidth: isMobileNav ? 120 : 200 }}>
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', verticalAlign: 'bottom' }}>
                {user?.name}
              </span>
            </Button>
          </Dropdown>
        </div>
      </Header>
      <Drawer
        title={t('app_name')}
        placement="left"
        onClose={() => setDrawerOpen(false)}
        open={drawerOpen}
        width={280}
        styles={{ body: { padding: 0 } }}
      >
        <Menu
          mode="vertical"
          selectedKeys={[location.pathname]}
          items={navItems}
          onClick={({ key }) => goNav(String(key))}
          style={{ borderInlineEnd: 'none' }}
        />
      </Drawer>
      <Content style={contentStyle}>
        <div style={{ width: '100%', maxWidth: 1680, margin: '0 auto' }}>
          <Outlet />
        </div>
      </Content>
    </Layout>
  );
}
