import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { useParams, useNavigate, Outlet } from 'react-router-dom';
import { Button, message, Divider, Select, Drawer, Spin, Tag, Space, Popconfirm, Typography, Tooltip } from 'antd';
import { useIsMobile } from '@/hooks/useIsMobile';
import {
  ArrowLeftOutlined, AppstoreOutlined, ApiOutlined, ClockCircleOutlined,
  RobotOutlined, DeleteOutlined, ShopOutlined, SettingOutlined,
} from '@ant-design/icons';
import { workspacesApi } from '@/api/modules/user/workspaces';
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
}: {
  wid: number;
  /** 工作区详情中的当前模型，与后端 default_model_id 一致 */
  defaultModelId?: number | null;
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

  return (
    <Select
      size="small"
      style={{ width: 160 }}
      placeholder="选择模型"
      value={activeId ?? undefined}
      onChange={handleChange}
      options={models.map((m) => ({ value: m.id, label: m.display_name }))}
    />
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
    try {
      await workspaceSkillsApi.install(wid, skillId);
      message.success('安装成功');
      setMarket((prev) => prev.map((m) => m.skill_id === skillId ? { ...m, installed: true } : m));
      workspaceSkillsApi.installed(wid).then(setSkills).catch(() => {});
    } catch { message.error('安装失败'); }
  };

  const handleUninstallSkill = async (bindingId: number) => {
    try {
      await workspaceSkillsApi.uninstall(wid, bindingId);
      message.success('已卸载');
      setSkills((prev) => prev.filter((s) => s.id !== bindingId));
    } catch { message.error('卸载失败'); }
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
                    <Popconfirm title="确定卸载？" onConfirm={() => handleUninstallSkill(s.id)}>
                      <Button size="small" type="text" danger icon={<DeleteOutlined />} />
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
                        : <Button size="small" type="primary" onClick={() => handleInstallSkill(item.skill_id)}>安装</Button>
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
  const wid = Number(workspaceId);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [fileDrawerOpen, setFileDrawerOpen] = useState(false);
  const isMobile = useIsMobile();

  useEffect(() => {
    workspacesApi.getWorkspace(wid).then(setWorkspace).catch(() => {});
  }, [wid]);

  const isPersonal = workspace?.type === 'personal_instance';

  const openFileDrawer = useCallback(() => setFileDrawerOpen(true), []);

  // 传给 AgentScopeRuntimeWebUI 的 rightHeader 内容（文件入口在 Chat 页与新建/历史同组图标）
  // 必须 memoize，否则每次 ChatLayout 重渲染都产生新对象，
  // 导致 options 变化，AgentScopeRuntimeWebUI 重新初始化，消息丢失
  const headerExtra = useMemo(() => (
    <Space size={isMobile ? 4 : 8} wrap align="center" style={{ rowGap: 4 }}>
      {!isMobile && (
        <ModelSelector
          wid={wid}
          defaultModelId={workspace?.default_model_id ?? null}
        />
      )}
      {isPersonal && <SettingsPanel wid={wid} compact={isMobile} />}
      {!isMobile && (
        <Button size="small" icon={<ArrowLeftOutlined />} onClick={() => navigate(ROUTES.USER_PLAZA)}>
          返回
        </Button>
      )}
    </Space>
  ), [wid, workspace?.default_model_id, isPersonal, navigate, isMobile]);

  return (
    <div className={layoutStyles.root}>
      <div className={layoutStyles.outlet}>
        <Outlet
          context={
            { workspaceId: wid, workspace, headerExtra, openFileDrawer } satisfies ChatContext
          }
        />
      </div>
      <FileManagerDrawer
        open={fileDrawerOpen}
        onClose={() => setFileDrawerOpen(false)}
        workspaceId={wid}
      />
    </div>
  );
}
