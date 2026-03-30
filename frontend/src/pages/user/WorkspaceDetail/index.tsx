import { useState, useEffect, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Card, Tabs, Row, Col, Button, Select, List, Empty, Spin, message, Tag, Space, Typography, Drawer, Modal, Divider, Popconfirm, Badge } from 'antd';
import { ArrowLeftOutlined, PlusOutlined, DeleteOutlined, ShopOutlined, UpOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { workspacesApi } from '@/api/modules/user/workspaces';
import { workspaceModelsApi } from '@/api/modules/user/workspaceModels';
import { workspaceMemoryApi } from '@/api/modules/user/workspaceMemory';
import { workspaceSkillsApi } from '@/api/modules/user/workspaceSkills';
import { workspaceMcpsApi } from '@/api/modules/user/workspaceMcps';
import { workspaceCronsApi } from '@/api/modules/user/workspaceCrons';
import MarkdownEditor from '@/components/MarkdownEditor';
import type { Workspace, ModelEntry, SkillBinding, McpBinding, SkillMarketItem, ScheduledTask } from '@/api/types';

// ===== Skills Tab =====
function SkillsTab({ wid, editable }: { wid: number; editable: boolean }) {
  const [skills, setSkills] = useState<SkillBinding[]>([]);
  const [market, setMarket] = useState<SkillMarketItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [marketOpen, setMarketOpen] = useState(false);
  const [marketLoading, setMarketLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try { setSkills(await workspaceSkillsApi.installed(wid)); } catch { /* ignore */ }
    setLoading(false);
  }, [wid]);

  useEffect(() => { load(); }, [load]);

  const openMarket = async () => {
    setMarketOpen(true);
    setMarketLoading(true);
    try { setMarket(await workspaceSkillsApi.market(wid)); } catch { /* ignore */ }
    setMarketLoading(false);
  };

  const handleInstall = async (skillId: number) => {
    try {
      await workspaceSkillsApi.install(wid, skillId);
      message.success('安装成功');
      load();
      setMarket((prev) => prev.map((m) => m.skill_id === skillId ? { ...m, installed: true } : m));
    } catch { message.error('安装失败'); }
  };

  const handleUpgrade = async (bindingId: number) => {
    try {
      await workspaceSkillsApi.upgrade(wid, bindingId);
      message.success('升级成功');
      load();
    } catch { message.error('升级失败'); }
  };

  const handleUninstall = async (bindingId: number) => {
    try {
      await workspaceSkillsApi.uninstall(wid, bindingId);
      message.success('已卸载');
      load();
    } catch { message.error('卸载失败'); }
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <div>
      {editable && (
        <div style={{ marginBottom: 16 }}>
          <Button icon={<ShopOutlined />} onClick={openMarket}>Skill 市场</Button>
        </div>
      )}
      {skills.length === 0 ? <Empty description="暂未安装 Skill" /> : (
        <Row gutter={[12, 12]}>
          {skills.map((s) => (
            <Col xs={24} sm={12} lg={8} key={s.id}>
              <Card size="small" style={{ borderRadius: 8 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <Space>
                    <Typography.Text strong>{s.skill_name || `Skill #${s.skill_id}`}</Typography.Text>
                    <Tag style={{ fontSize: 11 }}>v{s.installed_version}</Tag>
                    {s.status === 'detached' && <Tag color="warning">来源已移除</Tag>}
                    {s.has_update && <Tag color="blue">有新版本</Tag>}
                  </Space>
                  {editable && (
                    <Space size={4}>
                      {s.has_update && (
                        <Button size="small" type="link" icon={<UpOutlined />} onClick={() => handleUpgrade(s.id)}>升级</Button>
                      )}
                      <Popconfirm title="确定卸载？" onConfirm={() => handleUninstall(s.id)}>
                        <Button size="small" type="link" danger icon={<DeleteOutlined />} />
                      </Popconfirm>
                    </Space>
                  )}
                </div>
              </Card>
            </Col>
          ))}
        </Row>
      )}

      {/* Skill 市场 Drawer */}
      <Drawer title="Skill 市场" open={marketOpen} onClose={() => setMarketOpen(false)} width={520}>
        {marketLoading ? <Spin style={{ display: 'block', margin: '40px auto' }} /> : (
          <List dataSource={market} renderItem={(item) => (
            <List.Item key={item.skill_id} extra={
              item.installed
                ? <Tag color="success">已安装</Tag>
                : <Button size="small" type="primary" onClick={() => handleInstall(item.skill_id)}>安装</Button>
            }>
              <List.Item.Meta
                title={<Space>{item.name}<Tag style={{ fontSize: 11 }}>v{item.latest_version}</Tag></Space>}
                description={item.description}
              />
            </List.Item>
          )} />
        )}
      </Drawer>
    </div>
  );
}

// ===== MCPs Tab =====
function McpsTab({ wid, editable }: { wid: number; editable: boolean }) {
  const [mcps, setMcps] = useState<McpBinding[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try { setMcps(await workspaceMcpsApi.installed(wid)); } catch { /* ignore */ }
    setLoading(false);
  }, [wid]);

  useEffect(() => { load(); }, [load]);

  const handleUninstall = async (bindingId: number) => {
    try { await workspaceMcpsApi.uninstall(wid, bindingId); message.success('已卸载'); load(); }
    catch { message.error('卸载失败'); }
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <div>
      {mcps.length === 0 ? <Empty description="暂未安装 MCP" /> : (
        <Row gutter={[12, 12]}>
          {mcps.map((m) => (
            <Col xs={24} sm={12} lg={8} key={m.id}>
              <Card size="small" style={{ borderRadius: 8 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <Space>
                    <Typography.Text strong>{m.mcp_name || `MCP #${m.mcp_id}`}</Typography.Text>
                    <Tag color={m.relation_type === 'template_bundled' ? 'blue' : 'green'} style={{ fontSize: 11 }}>
                      {m.relation_type === 'template_bundled' ? '模板内置' : '手动安装'}
                    </Tag>
                  </Space>
                  {editable && (
                    <Popconfirm title="确定卸载？" onConfirm={() => handleUninstall(m.id)}>
                      <Button size="small" type="link" danger icon={<DeleteOutlined />} />
                    </Popconfirm>
                  )}
                </div>
              </Card>
            </Col>
          ))}
        </Row>
      )}
    </div>
  );
}

// ===== Memory Tab =====
function MemoryTab({ wid }: { wid: number }) {
  const [content, setContent] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    workspaceMemoryApi.read(wid, 'MEMORY.md')
      .then((r) => setContent(r.content || ''))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [wid]);

  const handleSave = async () => {
    setSaving(true);
    try { await workspaceMemoryApi.write(wid, 'MEMORY.md', content); message.success('保存成功'); }
    catch { message.error('保存失败'); }
    setSaving(false);
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;
  return (
    <div>
      <Typography.Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
        记忆文件用于存储 Agent 的长期记忆，支持 Markdown 格式
      </Typography.Text>
      <MarkdownEditor value={content} onChange={setContent} rows={15} />
      <Button type="primary" loading={saving} onClick={handleSave} style={{ marginTop: 16 }}>保存</Button>
    </div>
  );
}

// ===== Crons Tab =====
function CronsTab({ wid }: { wid: number }) {
  const [crons, setCrons] = useState<ScheduledTask[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try { setCrons(await workspaceCronsApi.list(wid)); } catch { /* ignore */ }
    setLoading(false);
  }, [wid]);

  useEffect(() => { load(); }, [load]);

  const handleDelete = async (id: number) => {
    try { await workspaceCronsApi.delete(wid, id); message.success('已删除'); load(); }
    catch { message.error('删除失败'); }
  };

  const handleToggle = async (id: number, status: string) => {
    try {
      if (status === 'active') await workspaceCronsApi.pause(wid, id);
      else await workspaceCronsApi.resume(wid, id);
      load();
    } catch { message.error('操作失败'); }
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;
  if (crons.length === 0) return <Empty description="暂无定时任务" />;

  return (
    <List dataSource={crons} renderItem={(c) => (
      <List.Item key={c.id} extra={
        <Space>
          <Button size="small" onClick={() => handleToggle(c.id, c.status)}>
            {c.status === 'active' ? '暂停' : '恢复'}
          </Button>
          <Popconfirm title="确定删除？" onConfirm={() => handleDelete(c.id)}>
            <Button size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      }>
        <List.Item.Meta
          title={<Space>{c.task_name || `任务 #${c.id}`}<Tag color={c.status === 'active' ? 'green' : 'default'}>{c.status}</Tag></Space>}
          description={`Cron: ${c.cron_expr}`}
        />
      </List.Item>
    )} />
  );
}

// ===== Models Tab =====
function ModelsTab({ wid }: { wid: number }) {
  const [models, setModels] = useState<ModelEntry[]>([]);
  const [activeModelId, setActiveModelId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [switching, setSwitching] = useState(false);

  useEffect(() => {
    workspaceModelsApi.available(wid)
      .then(setModels)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [wid]);

  const handleSwitch = async (modelId: number) => {
    setSwitching(true);
    try {
      await workspaceModelsApi.switchActive(wid, modelId);
      setActiveModelId(modelId);
      message.success('模型已切换');
    } catch { message.error('切换失败'); }
    setSwitching(false);
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <div style={{ maxWidth: 480 }}>
      <Typography.Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
        选择此工作区使用的 LLM 模型
      </Typography.Text>
      <Select
        style={{ width: '100%' }}
        placeholder="选择模型"
        value={activeModelId}
        loading={switching}
        onChange={handleSwitch}
        options={models.map((m) => ({
          value: m.id,
          label: (
            <Space>
              {m.display_name}
              <Tag style={{ fontSize: 11 }}>{m.model_key}</Tag>
              {m.is_default && <Tag color="green" style={{ fontSize: 11 }}>默认</Tag>}
            </Space>
          ),
        }))}
      />
    </div>
  );
}

// ===== 主页面 =====
export default function WorkspaceDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const wid = Number(id);

  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    workspacesApi.getWorkspace(wid)
      .then(setWorkspace)
      .catch(() => navigate('/user/workspaces'))
      .finally(() => setLoading(false));
  }, [wid, navigate]);

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;
  if (!workspace) return null;

  const isPersonal = workspace.type === 'personal_instance';

  const tabs = [
    { key: 'skills', label: 'Skills', children: <SkillsTab wid={wid} editable={isPersonal} /> },
    { key: 'mcps', label: 'MCP', children: <McpsTab wid={wid} editable={isPersonal} /> },
    {
      key: 'memory', label: '记忆',
      children: isPersonal ? <MemoryTab wid={wid} /> : <Empty description="模板直用不支持编辑记忆" style={{ marginTop: 40 }} />
    },
    { key: 'crons', label: '定时任务', children: <CronsTab wid={wid} /> },
    { key: 'models', label: '模型', children: <ModelsTab wid={wid} /> },
  ];

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 24 }}>
        <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/user/workspaces')} />
        <div>
          <Typography.Title level={4} style={{ margin: 0 }}>{workspace.name || `工作区 #${workspace.id}`}</Typography.Title>
          <Space>
            <Tag color={isPersonal ? 'green' : 'blue'}>{isPersonal ? '个人实例' : '模板直用'}</Tag>
            <Tag color={workspace.sync_status === 'synced' ? 'success' : workspace.sync_status === 'syncing' ? 'processing' : 'error'}>
              {workspace.sync_status === 'synced' ? '已同步' : workspace.sync_status === 'syncing' ? '同步中' : '同步失败'}
            </Tag>
          </Space>
        </div>
        <Button type="primary" style={{ marginLeft: 'auto' }} onClick={() => navigate(`/user/chat/${workspace.id}`)}>
          进入对话
        </Button>
      </div>

      {!isPersonal && (
        <Card style={{ marginBottom: 16, background: '#fffbe6', border: '1px solid #ffe58f' }} size="small">
          <Typography.Text type="warning">模板直用模式：Skills、MCP 由模板管理员统一配置，不支持手动修改。</Typography.Text>
        </Card>
      )}

      <Card>
        <Tabs defaultActiveKey="skills" items={tabs} />
      </Card>
    </div>
  );
}
