import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { useParams, useNavigate, Outlet } from 'react-router-dom';
import { Layout, Button, message, Divider, Select, Drawer, Spin, Tag, Space, Popconfirm, Typography, Tooltip, Menu, Alert } from 'antd';
import {
  isWorkspaceNotFoundError,
  notifyWorkspaceAccessDeniedAndGoHome,
} from '@/utils/workspaceAccessDenied';
import { useTranslation } from 'react-i18next';
import { useIsMobile } from '@/hooks/useIsMobile';
import {
  ArrowLeftOutlined, AppstoreOutlined, ApiOutlined, ClockCircleOutlined,
  RobotOutlined, DeleteOutlined, ShopOutlined, SettingOutlined, MessageOutlined,
} from '@ant-design/icons';
import { workspacesApi } from '@/api/modules/user/workspaces';
import { tryWarmup } from '@/utils/warmupManager';
import { workspaceModelsApi } from '@/api/modules/user/workspaceModels';
import { workspaceSkillsApi } from '@/api/modules/user/workspaceSkills';
import { workspaceMcpsApi } from '@/api/modules/user/workspaceMcps';
import { workspaceCronsApi } from '@/api/modules/user/workspaceCrons';
import { workspaceMemoryApi } from '@/api/modules/user/workspaceMemory';
import MarkdownEditor from '@/components/MarkdownEditor';
import { FileManagerDrawer } from '@/components/FileManagerDrawer';
import type { Workspace, ModelEntry, SkillBinding, McpBinding, SkillMarketItem, ScheduledTask } from '@/api/types';
import layoutStyles from '@/layouts/ChatLayout/index.module.less';
import { ROUTES } from '@/router/constants';
import { mergeChatLeftHeaderTitle } from '@/pages/user/Chat/platformChatUiDefaults';
import { useWxWorkIosChatViewportFix } from '@/hooks/useWxWorkIosChatViewportFix';

const { Sider, Content: AntContent } = Layout;

export interface ChatContext {
  workspaceId: number;
  workspace: Workspace | null;
  headerExtra: React.ReactNode;
  openFileDrawer: () => void;
}

// ===== 模型选择器（桌面顶栏；移动端见 PlatformChatHeaderActions 内图标下拉）=====
export function ModelSelector({
  wid,
  defaultModelId,
  showInlineLabel,
}: {
  wid: number;
  /** 工作区详情中的当前模型，与后端 default_model_id 一致 */
  defaultModelId?: number | null;
  /** 桌面顶栏：在 Select 左侧展示「选择模型」文案 */
  showInlineLabel?: boolean;
}) {
  const [models, setModels] = useState<ModelEntry[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const userChangedRef = useRef(false);

  useEffect(() => {
    userChangedRef.current = false;
  }, [wid]);

  useEffect(() => {
    workspaceModelsApi.available(wid).then(setModels).catch(() => {});
  }, [wid]);

  useEffect(() => {
    if (models.length === 0 || userChangedRef.current) return;
    const fromWs =
      defaultModelId != null && models.some((m) => m.id === defaultModelId)
        ? defaultModelId
        : null;
    const fallback =
      models.find((m) => m.is_default)?.id ?? models[0]?.id ?? null;
    setActiveId(fromWs ?? fallback);
  }, [models, defaultModelId]);

  const handleChange = async (id: number) => {
    userChangedRef.current = true;
    try {
      await workspaceModelsApi.switchActive(wid, id);
      setActiveId(id);
      message.success('模型已切换');
    } catch {
      message.error('切换失败');
    }
  };

  if (models.length === 0) return null;

  const selectEl = (
    <Select
      size="small"
      style={{ width: 160, minWidth: 120 }}
      placeholder="选择模型"
      value={activeId ?? undefined}
      onChange={handleChange}
      options={models.map((m) => ({ value: m.id, label: m.display_name }))}
    />
  );

  if (!showInlineLabel) return selectEl;

  return (
    <Space size={6} align="center" wrap={false} style={{ flexShrink: 0 }}>
      <Typography.Text style={{ fontSize: 13, whiteSpace: 'nowrap' }}>
        选择模型
      </Typography.Text>
      {selectEl}
    </Space>
  );
}

// ===== 设置面板（仅个人实例）=====
function SettingsPanel({ wid, compact }: { wid: number; compact?: boolean }) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeTab, setActiveTab] = useState('skills');
  const [skills, setSkills] = useState<SkillBinding[]>([]);
  const [market, setMarket] = useState<SkillMarketItem[]>([]);
  const [mcps, setMcps] = useState<McpBinding[]>([]);
  const [crons, setCrons] = useState<ScheduledTask[]>([]);
  const [memory, setMemory] = useState('');
  const [memorySaving, setMemorySaving] = useState(false);
  const [marketLoading, setMarketLoading] = useState(false);
  const [showMarket, setShowMarket] = useState(false);
  const [installingSkillId, setInstallingSkillId] = useState<number | null>(null);
  const [uninstallingBindingId, setUninstallingBindingId] = useState<number | null>(null);

  const loadTab = useCallback(async (tab: string) => {
    if (tab === 'skills') {
      workspaceSkillsApi.installed(wid).then(setSkills).catch(() => {});
    } else if (tab === 'mcps') {
      workspaceMcpsApi.installed(wid).then(setMcps).catch(() => {});
    } else if (tab === 'crons') {
      workspaceCronsApi.list(wid).then(setCrons).catch(() => {});
    } else if (tab === 'memory') {
      workspaceMemoryApi.read(wid, 'MEMORY.md').then((r) => setMemory(r.content || '')).catch(() => {});
    }
  }, [wid]);

  const openDrawer = (tab: string) => {
    setActiveTab(tab);
    setDrawerOpen(true);
    loadTab(tab);
  };

  const openMarket = async () => {
    setShowMarket(true);
    setMarketLoading(true);
    workspaceSkillsApi.market(wid).then(setMarket).catch(() => {}).finally(() => setMarketLoading(false));
  };

  const handleInstallSkill = async (skillId: number) => {
    setInstallingSkillId(skillId);
    try {
      await workspaceSkillsApi.install(wid, skillId);
      message.success('安装成功');
      setMarket((prev) => prev.map((m) => m.skill_id === skillId ? { ...m, installed: true } : m));
      workspaceSkillsApi.installed(wid).then(setSkills).catch(() => {});
    } catch { message.error('安装失败'); }
    finally { setInstallingSkillId(null); }
  };

  const handleUninstallSkill = async (bindingId: number) => {
    setUninstallingBindingId(bindingId);
    try {
      await workspaceSkillsApi.uninstall(wid, bindingId);
      message.success('已卸载');
      setSkills((prev) => prev.filter((s) => s.id !== bindingId));
    } catch { message.error('卸载失败'); }
    finally { setUninstallingBindingId(null); }
  };

  const handleSaveMemory = async () => {
    setMemorySaving(true);
    try { await workspaceMemoryApi.write(wid, 'MEMORY.md', memory); message.success('保存成功'); }
    catch { message.error('保存失败'); }
    setMemorySaving(false);
  };

  const settingItems = [
    { key: 'skills', icon: <AppstoreOutlined />, label: 'Skills' },
    { key: 'mcps', icon: <ApiOutlined />, label: 'MCP' },
    { key: 'crons', icon: <ClockCircleOutlined />, label: '定时任务' },
    { key: 'memory', icon: <RobotOutlined />, label: '大脑记忆' },
  ];

  return (
    <>
      {compact ? (
        <Tooltip title="设置">
          <Button
            size="small"
            icon={<SettingOutlined />}
            onClick={() => openDrawer('skills')}
            aria-label="设置"
          />
        </Tooltip>
      ) : (
        <Button
          size="small"
          icon={<SettingOutlined />}
          onClick={() => openDrawer('skills')}
        >
          设置
        </Button>
      )}

      <Drawer
        title="工作区设置"
        open={drawerOpen}
        onClose={() => { setDrawerOpen(false); setShowMarket(false); }}
        width={compact ? '100%' : 420}
        styles={{ body: { padding: 0 } }}
      >
        {/* 设置导航 */}
        <div style={{ display: 'flex', borderBottom: '1px solid #f0f0f0' }}>
          {settingItems.map((item) => (
            <div
              key={item.key}
              onClick={() => { setActiveTab(item.key); loadTab(item.key); setShowMarket(false); }}
              style={{
                flex: 1, padding: '10px 4px', cursor: 'pointer', textAlign: 'center',
                borderBottom: activeTab === item.key ? '2px solid #1677ff' : '2px solid transparent',
                color: activeTab === item.key ? '#1677ff' : '#555',
                fontSize: 12,
              }}
            >
              {item.icon}
              <div style={{ marginTop: 2 }}>{item.label}</div>
            </div>
          ))}
        </div>

        <div style={{ padding: 16 }}>
          {/* Skills Tab */}
          {activeTab === 'skills' && (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 12 }}>
                <Typography.Text strong>已安装 ({skills.length})</Typography.Text>
                <Button size="small" icon={<ShopOutlined />} onClick={openMarket}>Skill 市场</Button>
              </div>
              {skills.length === 0 ? (
                <Typography.Text type="secondary">暂未安装 Skill</Typography.Text>
              ) : (
                skills.map((s) => (
                  <div key={s.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid #f0f0f0' }}>
                    <Space>
                      <Typography.Text>{s.skill_name || `Skill #${s.skill_id}`}</Typography.Text>
                      <Tag style={{ fontSize: 11 }}>v{s.installed_version}</Tag>
                      {s.has_update && <Tag color="blue" style={{ fontSize: 11 }}>有更新</Tag>}
                    </Space>
                    <Popconfirm
                      title="确定卸载？"
                      onConfirm={() => handleUninstallSkill(s.id)}
                    >
                      <Button
                        size="small"
                        type="text"
                        danger
                        icon={<DeleteOutlined />}
                        loading={uninstallingBindingId === s.id}
                        disabled={
                          uninstallingBindingId !== null
                          && uninstallingBindingId !== s.id
                        }
                      />
                    </Popconfirm>
                  </div>
                ))
              )}
              {showMarket && (
                <>
                  <Divider>Skill 市场</Divider>
                  {marketLoading ? <Spin /> : market.map((item) => (
                    <div key={item.skill_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid #f0f0f0' }}>
                      <div>
                        <Typography.Text>{item.name}</Typography.Text>
                        <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block' }}>{item.description}</Typography.Text>
                      </div>
                      {item.installed
                        ? <Tag color="success">已安装</Tag>
                        : (
                          <Button
                            size="small"
                            type="primary"
                            loading={installingSkillId === item.skill_id}
                            disabled={
                              installingSkillId !== null
                              && installingSkillId !== item.skill_id
                            }
                            onClick={() => handleInstallSkill(item.skill_id)}
                          >
                            安装
                          </Button>
                        )
                      }
                    </div>
                  ))}
                </>
              )}
            </div>
          )}

          {/* MCPs Tab */}
          {activeTab === 'mcps' && (
            <div>
              <Typography.Text strong style={{ display: 'block', marginBottom: 12 }}>已安装 MCP ({mcps.length})</Typography.Text>
              {mcps.length === 0 ? (
                <Typography.Text type="secondary">暂未安装 MCP</Typography.Text>
              ) : (
                mcps.map((m) => (
                  <div key={m.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid #f0f0f0' }}>
                    <Space>
                      <Typography.Text>{m.mcp_name || `MCP #${m.mcp_id}`}</Typography.Text>
                      <Tag color={m.relation_type === 'template_bundled' ? 'blue' : 'green'} style={{ fontSize: 11 }}>
                        {m.relation_type === 'template_bundled' ? '模板内置' : '手动安装'}
                      </Tag>
                    </Space>
                  </div>
                ))
              )}
            </div>
          )}

          {/* Crons Tab */}
          {activeTab === 'crons' && (
            <div>
              <Typography.Text strong style={{ display: 'block', marginBottom: 12 }}>定时任务 ({crons.length})</Typography.Text>
              {crons.length === 0 ? (
                <Typography.Text type="secondary">暂无定时任务</Typography.Text>
              ) : (
                crons.map((c) => (
                  <div key={c.id} style={{ padding: '8px 0', borderBottom: '1px solid #f0f0f0' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <Typography.Text>{c.task_name || `任务 #${c.id}`}</Typography.Text>
                      <Tag color={c.status === 'active' ? 'green' : 'default'}>{c.status}</Tag>
                    </div>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>{c.cron_expr}</Typography.Text>
                  </div>
                ))
              )}
            </div>
          )}

          {/* Memory Tab */}
          {activeTab === 'memory' && (
            <div>
              <Typography.Text type="secondary" style={{ display: 'block', marginBottom: 8, fontSize: 12 }}>
                Agent 的长期记忆，支持 Markdown 格式
              </Typography.Text>
              <MarkdownEditor value={memory} onChange={setMemory} rows={12} />
              <Button type="primary" loading={memorySaving} onClick={handleSaveMemory} style={{ marginTop: 12 }} block>
                保存
              </Button>
            </div>
          )}
        </div>
      </Drawer>
    </>
  );
}

// ===== 主布局 =====
export default function ChatLayout() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const navigate = useNavigate();
  const { t } = useTranslation();
  const wid = Number(workspaceId);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [bootstrapping, setBootstrapping] = useState(true);
  const [fileDrawerOpen, setFileDrawerOpen] = useState(false);
  const [syncPollingTimer, setSyncPollingTimer] = useState<ReturnType<typeof setInterval> | null>(null);
  const isMobile = useIsMobile();
  const wxWorkShellRef = useRef<HTMLDivElement>(null);
  useWxWorkIosChatViewportFix(isMobile, wxWorkShellRef);

  // sync_status 轮询：当 workspace 处于 syncing 状态时，定期刷新
  useEffect(() => {
    if (!workspace || workspace.sync_status !== 'syncing') {
      if (syncPollingTimer) {
        clearInterval(syncPollingTimer);
        setSyncPollingTimer(null);
      }
      return;
    }

    const timer = setInterval(() => {
      workspacesApi.getWorkspace(wid).then((ws) => {
        setWorkspace(ws);
        if (ws.sync_status !== 'syncing') {
          clearInterval(timer);
          setSyncPollingTimer(null);
        }
      }).catch(() => {});
    }, 3000);

    setSyncPollingTimer(timer);

    return () => {
      clearInterval(timer);
      setSyncPollingTimer(null);
    };
  }, [workspace?.sync_status, wid]);

  useEffect(() => {
    let cancelled = false;
    let cancelRedirect: (() => void) | undefined;

    setBootstrapping(true);
    setWorkspace(null);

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
        setBootstrapping(false);
        // 触发预热（带去重，fire-and-forget）
        tryWarmup(wid, workspacesApi.warmup);
      })
      .catch((err) => {
        if (cancelled) return;
        if (isWorkspaceNotFoundError(err)) {
          cancelRedirect = notifyWorkspaceAccessDeniedAndGoHome(navigate);
          return;
        }
        message.error('加载工作区失败');
        navigate(ROUTES.USER_PLAZA, { replace: true });
        setBootstrapping(false);
      });

    return () => {
      cancelled = true;
      cancelRedirect?.();
    };
  }, [wid, navigate]);

  const isPersonal = workspace?.type === 'personal_instance';

  const openFileDrawer = useCallback(() => setFileDrawerOpen(true), []);

  const handlePlazaSidebarMenuClick = useCallback(
    ({ key }: { key: string }) => {
      if (key === 'chat') {
        navigate(`/user/chat/${wid}`);
      }
    },
    [navigate, wid],
  );

  const plazaSidebarMenuItems = useMemo(
    () => [
      {
        type: 'group' as const,
        label: '',
        key: 'chat-group',
        children: [
          {
            key: 'chat',
            icon: <MessageOutlined />,
            label: t('workspace.sidebar_chat'),
          },
        ],
      },
    ],
    [t],
  );

  /** 与聊天顶栏一致：工作区 name，广场 template_direct 用 template_name（模板 / Agent 名称） */
  const plazaSidebarAgentTitle = useMemo(
    () => mergeChatLeftHeaderTitle(t, workspace),
    [t, workspace],
  );

  const plazaDesktopSidebar = useMemo(
    () => (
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
            onClick={() => navigate(ROUTES.USER_PLAZA)}
          />
          <Typography.Text strong ellipsis style={{ flex: 1 }}>
            {plazaSidebarAgentTitle}
          </Typography.Text>
        </div>
        <Menu
          mode="inline"
          selectedKeys={['chat']}
          onClick={handlePlazaSidebarMenuClick}
          items={plazaSidebarMenuItems}
          style={{ border: 'none', flex: 1, overflow: 'auto' }}
        />
      </>
    ),
    [
      plazaSidebarAgentTitle,
      navigate,
      handlePlazaSidebarMenuClick,
      plazaSidebarMenuItems,
    ],
  );

  // 传给 AgentScopeRuntimeWebUI 的 rightHeader 内容（文件入口在 Chat 页与新建/历史同组图标）
  // 必须 memoize，否则每次 ChatLayout 重渲染都产生新对象，
  // 导致 options 变化，AgentScopeRuntimeWebUI 重新初始化，消息丢失
  const headerExtra = useMemo(() => (
    <Space size={isMobile ? 4 : 8} wrap align="center" style={{ rowGap: 4 }}>
      {!isMobile && (
        <ModelSelector
          wid={wid}
          defaultModelId={workspace?.default_model_id ?? null}
          showInlineLabel
        />
      )}
      {isPersonal && <SettingsPanel wid={wid} compact={isMobile} />}
    </Space>
  ), [wid, workspace?.default_model_id, isPersonal, isMobile]);

  // 同步状态提示
  const syncStatusBanner = useMemo(() => {
    if (!workspace) return null;
    if (workspace.sync_status === 'syncing') {
      return (
        <Alert
          type="info"
          showIcon
          icon={<Spin size="small" />}
          message="Agent 初始化中"
          description="正在加载技能和配置，聊天功能将在稍后就绪，请稍候..."
          style={{ borderRadius: 0, flexShrink: 0 }}
        />
      );
    }
    if (workspace.sync_status === 'sync_failed') {
      return (
        <Alert
          type="warning"
          showIcon
          message="Agent 初始化失败"
          description={
            <Space>
              <span>部分功能可能不可用，已记录错误信息。</span>
              <Button
                size="small"
                type="link"
                onClick={() => {
                  workspacesApi.getWorkspace(wid).then(setWorkspace).catch(() => {});
                }}
              >
                刷新状态
              </Button>
            </Space>
          }
          style={{ borderRadius: 0, flexShrink: 0 }}
        />
      );
    }
    return null;
  }, [workspace?.sync_status, wid]);

  const outletContext = useMemo(
    (): ChatContext => ({
      workspaceId: wid,
      workspace,
      headerExtra,
      openFileDrawer,
    }),
    [wid, workspace, headerExtra, openFileDrawer],
  );

  if (bootstrapping) {
    return (
      <div
        className="dc-full-viewport"
        style={{
          display: 'flex',
          justifyContent: 'center',
          alignItems: 'center',
        }}
      >
        <Spin size="large" />
      </div>
    );
  }

  return (
    <div ref={wxWorkShellRef} className={layoutStyles.root}>
      {!isMobile ? (
        <Layout
          className="dc-workspace-layout"
          style={{
            flex: 1,
            minHeight: 0,
            overflow: 'hidden',
            background: 'transparent',
          }}
        >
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
            {plazaDesktopSidebar}
          </Sider>
          <AntContent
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
            {syncStatusBanner}
            <div className={layoutStyles.outlet}>
              <Outlet context={outletContext} />
            </div>
          </AntContent>
        </Layout>
      ) : (
        <div className={layoutStyles.outlet}>
          {syncStatusBanner}
          <Outlet context={outletContext} />
        </div>
      )}
      <FileManagerDrawer
        open={fileDrawerOpen}
        onClose={() => setFileDrawerOpen(false)}
        workspaceId={wid}
      />
    </div>
  );
}
