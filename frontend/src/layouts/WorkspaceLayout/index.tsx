import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { useParams, useNavigate, useLocation, Outlet } from 'react-router-dom';
import { Layout, Menu, Typography, Spin, Button, Drawer, message } from 'antd';
import {
  MessageOutlined, FolderOutlined, AppstoreOutlined, ApiOutlined,
  SettingOutlined, RobotOutlined, DatabaseOutlined, TeamOutlined,
  ArrowLeftOutlined, WechatOutlined, ClockCircleOutlined, IdcardOutlined,
} from '@ant-design/icons';
import { useIsMobile } from '@/hooks/useIsMobile';
import { useTranslation } from 'react-i18next';
import { workspacesApi } from '@/api/modules/user/workspaces';
import { tryWarmup } from '@/utils/warmupManager';
import type { Workspace } from '@/api/types';
import {
  isWorkspaceNotFoundError,
  notifyWorkspaceAccessDeniedAndGoHome,
} from '@/utils/workspaceAccessDenied';
import { useWxWorkIosChatViewportFix } from '@/hooks/useWxWorkIosChatViewportFix';
import workspaceShellStyles from '@/layouts/WorkspaceLayout/index.module.less';

const { Sider, Content } = Layout;

const MENU_ITEMS = [
  { type: 'group' as const, label: '', key: 'chat-group', children: [
    { key: 'chat', icon: <MessageOutlined />, labelKey: 'workspace.sidebar_chat' },
  ]},
  { type: 'group' as const, label: 'Agent', key: 'agent-group', children: [
    { key: 'skills', icon: <AppstoreOutlined />, labelKey: 'workspace.sidebar_skills' },
    { key: 'mcps', icon: <ApiOutlined />, labelKey: 'workspace.sidebar_mcp' },
    { key: 'channels', icon: <WechatOutlined />, label: 'IM 配置' },
    { key: 'workspace', icon: <FolderOutlined />, labelKey: 'workspace.sidebar_workspace' },
    { key: 'config', icon: <SettingOutlined />, label: '运行配置' },
    { key: 'basic', icon: <IdcardOutlined />, labelKey: 'workspace.sidebar_basic_info' },
    { key: 'crons', icon: <ClockCircleOutlined />, label: '定时任务' },
  ]},
];

export interface WorkspaceContext {
  workspaceId: number;
  workspace: Workspace | null;
  /** 窄屏：打开/关闭左侧导航抽屉（设置按钮或顶栏入口） */
  toggleWorkspaceSider?: () => void;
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
  const [menuDrawerOpen, setMenuDrawerOpen] = useState(false);
  const wxWorkShellRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    let cancelRedirect: (() => void) | undefined;

    setLoading(true);

    if (!Number.isFinite(wid) || wid <= 0) {
      cancelRedirect = notifyWorkspaceAccessDeniedAndGoHome(navigate);
      return () => {
        cancelled = true;
        cancelRedirect?.();
      };
    }
    workspacesApi
      .getWorkspace(wid)
      .then((ws) => {
        if (cancelled) return;
        setWorkspace(ws);
        // 触发预热（带去重，fire-and-forget）
        tryWarmup(wid, workspacesApi.warmup);
      })
      .catch((err) => {
        if (cancelled) return;
        if (isWorkspaceNotFoundError(err)) {
          cancelRedirect = notifyWorkspaceAccessDeniedAndGoHome(navigate);
        } else {
          message.error('加载工作区失败');
          navigate('/user/workspaces');
        }
      })
      .finally(() => {
        if (!cancelled && !cancelRedirect) setLoading(false);
      });

    return () => {
      cancelled = true;
      cancelRedirect?.();
    };
  }, [wid, navigate, location.pathname]);

  // Derive selected key from URL
  const pathParts = location.pathname.split('/');
  const selectedKey = pathParts[pathParts.length - 1] || 'chat';
  const isWorkspaceChatView = selectedKey === 'chat';

  useWxWorkIosChatViewportFix(isMobile && isWorkspaceChatView, wxWorkShellRef);

  const menuItems = MENU_ITEMS.map((group) => ({
    ...group,
    children: group.children.map((item) => ({
      key: item.key,
      icon: item.icon,
      label: item.label || (item.labelKey ? t(item.labelKey) : ''),
    })),
  }));

  const handleMenuClick = useCallback(
    ({ key }: { key: string }) => {
      navigate(`/user/workspaces/${wid}/${key}`);
      if (isMobile) setMenuDrawerOpen(false);
    },
    [wid, navigate, isMobile],
  );

  const toggleWorkspaceSider = useCallback(() => {
    setMenuDrawerOpen((o) => !o);
  }, []);

  const outletContext = useMemo(
    (): WorkspaceContext => ({
      workspaceId: wid,
      workspace,
      toggleWorkspaceSider: isMobile ? toggleWorkspaceSider : undefined,
    }),
    [wid, workspace, isMobile, toggleWorkspaceSider],
  );

  if (loading) {
    return (
      <div className="dc-full-viewport" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
        <Spin size="large" />
      </div>
    );
  }

  const sidebarContent = (
    <>
      <div
        style={{
          height: 56,
          display: 'flex',
          alignItems: 'center',
          padding: '0 12px',
          gap: 8,
          borderBottom: '1px solid #f0f0f0',
          flexShrink: 0,
        }}
      >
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
    </>
  );

  return (
    <div ref={wxWorkShellRef} className={workspaceShellStyles.shell}>
      <Layout
        className="dc-workspace-layout"
        style={{
          flex: 1,
          minHeight: 0,
          height: '100%',
          maxHeight: '100%',
          overflow: 'hidden',
        }}
      >
      {!isMobile ? (
        <Sider
          width={240}
          collapsible
          collapsed={false}
          collapsedWidth={80}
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
          {sidebarContent}
        </Sider>
      ) : null}
      <Content
        style={{
          flex: 1,
          minHeight: 0,
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          background: '#f5f5f5',
          position: 'relative',
        }}
      >
        {isMobile && !isWorkspaceChatView && (
          <div
            style={{
              flexShrink: 0,
              display: 'flex',
              alignItems: 'center',
              padding: '8px 12px',
              paddingTop: 'max(8px, env(safe-area-inset-top, 0px))',
              background: '#fff',
              borderBottom: '1px solid #f0f0f0',
            }}
          >
            <Button
              type="text"
              icon={<SettingOutlined />}
              onClick={toggleWorkspaceSider}
              aria-label={t('workspace.open_menu')}
            />
          </div>
        )}
        <div
          style={{
            flex: 1,
            minHeight: 0,
            display: 'flex',
            flexDirection: 'column',
            overflow: isWorkspaceChatView ? 'hidden' : 'auto',
            WebkitOverflowScrolling: 'touch',
          }}
        >
          <Outlet context={outletContext} />
        </div>
      </Content>
      {isMobile ? (
        <Drawer
          placement="left"
          width={280}
          open={menuDrawerOpen}
          onClose={() => setMenuDrawerOpen(false)}
          closable={false}
          maskClosable
          destroyOnClose={false}
          styles={{
            body: {
              padding: 0,
              display: 'flex',
              flexDirection: 'column',
              height: '100%',
            },
          }}
          style={{ zIndex: 1100 }}
        >
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              height: '100%',
              background: '#fff',
            }}
          >
            {sidebarContent}
          </div>
        </Drawer>
      ) : null}
      </Layout>
    </div>
  );
}
