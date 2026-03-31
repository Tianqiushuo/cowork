import { useState, useEffect } from 'react';
import { useParams, useNavigate, useLocation, Outlet } from 'react-router-dom';
import { Layout, Menu, Typography, Spin, Button } from 'antd';
import {
  MessageOutlined, FolderOutlined, AppstoreOutlined, ApiOutlined,
  SettingOutlined, RobotOutlined, DatabaseOutlined, TeamOutlined,
  ArrowLeftOutlined, WechatOutlined, ClockCircleOutlined, MenuOutlined,
} from '@ant-design/icons';
import { useIsMobile } from '@/hooks/useIsMobile';
import { useTranslation } from 'react-i18next';
import { workspacesApi } from '@/api/modules/user/workspaces';
import type { Workspace } from '@/api/types';

const { Sider, Content } = Layout;

const MENU_ITEMS = [
  { type: 'group' as const, label: '', key: 'chat-group', children: [
    { key: 'chat', icon: <MessageOutlined />, labelKey: 'workspace.sidebar_chat' },
  ]},
  { type: 'group' as const, label: 'Agent', key: 'agent-group', children: [
    { key: 'workspace', icon: <FolderOutlined />, labelKey: 'workspace.sidebar_workspace' },
    { key: 'skills', icon: <AppstoreOutlined />, labelKey: 'workspace.sidebar_skills' },
    { key: 'mcps', icon: <ApiOutlined />, labelKey: 'workspace.sidebar_mcp' },
    { key: 'channels', icon: <WechatOutlined />, label: 'IM 配置' },
    { key: 'config', icon: <SettingOutlined />, label: '运行配置' },
    { key: 'crons', icon: <ClockCircleOutlined />, label: '定时任务' },
  ]},
];

export interface WorkspaceContext {
  workspaceId: number;
  workspace: Workspace | null;
}

export default function WorkspaceLayout() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useTranslation();
  const wid = Number(id);

  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [loading, setLoading] = useState(true);
  const isMobile = useIsMobile();
  const [siderCollapsed, setSiderCollapsed] = useState(true);

  useEffect(() => {
    workspacesApi.getWorkspace(wid)
      .then(setWorkspace)
      .catch(() => navigate('/user/workspaces'))
      .finally(() => setLoading(false));
  }, [wid, navigate]);

  // Derive selected key from URL
  const pathParts = location.pathname.split('/');
  const selectedKey = pathParts[pathParts.length - 1] || 'chat';

  const menuItems = MENU_ITEMS.map((group) => ({
    ...group,
    children: group.children.map((item) => ({
      key: item.key,
      icon: item.icon,
      label: item.label || (item.labelKey ? t(item.labelKey) : ''),
    })),
  }));

  const handleMenuClick = ({ key }: { key: string }) => {
    navigate(`/user/workspaces/${wid}/${key}`);
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
        <Spin size="large" />
      </div>
    );
  }

  return (
    <Layout style={{ height: '100vh' }}>
      <Sider
        width={240}
        collapsible
        collapsed={isMobile ? siderCollapsed : false}
        collapsedWidth={isMobile ? 0 : 80}
        trigger={null}
        breakpoint="md"
        style={{
          background: '#fff',
          borderRight: '1px solid #f0f0f0',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}
      >
        <div style={{
          height: 56,
          display: 'flex',
          alignItems: 'center',
          padding: '0 12px',
          gap: 8,
          borderBottom: '1px solid #f0f0f0',
        }}>
          <Button
            type="text"
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={() => navigate('/user/workspaces')}
          />
          <Typography.Text strong ellipsis style={{ flex: 1 }}>
            {workspace?.name || `Agent #${wid}`}
          </Typography.Text>
        </div>
        <Menu
          mode="inline"
          selectedKeys={[selectedKey]}
          onClick={handleMenuClick}
          items={menuItems}
          style={{ border: 'none', flex: 1, overflow: 'auto' }}
        />
      </Sider>
      <Content style={{ overflow: 'auto', background: '#f5f5f5', position: 'relative' }}>
        {isMobile && (
          <Button
            type="primary"
            icon={<MenuOutlined />}
            onClick={() => setSiderCollapsed(!siderCollapsed)}
            style={{
              position: 'fixed',
              top: 16,
              left: 16,
              zIndex: 1000,
            }}
          />
        )}
        <Outlet context={{ workspaceId: wid, workspace } satisfies WorkspaceContext} />
      </Content>
    </Layout>
  );
}
