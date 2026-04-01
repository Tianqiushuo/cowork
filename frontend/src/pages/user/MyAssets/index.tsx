import { useState, useEffect, useCallback } from 'react';
import { Tabs, Button, Drawer, Form, Input, Select, Upload, message, Spin, List, Modal, Tag, Space, Typography } from 'antd';
import { PlusOutlined, UploadOutlined, DeleteOutlined, HistoryOutlined } from '@ant-design/icons';
import { userSkillsApi } from '@/api/modules/user/userSkills';
import { userMcpsApi } from '@/api/modules/user/userMcps';
import SkillCard from '@/components/SkillCard';
import SkillDetailDrawer from '@/components/SkillDetailDrawer';
import SkillEmptyState from '@/components/SkillEmptyState';
import type { Skill, Mcp, SkillVersion } from '@/api/types';
import './index.css';

// ===== 发布版本 Drawer =====
function PublishVersionDrawer({ skill, open, onClose, onSaved }: {
  skill: Skill | null; open: boolean; onClose: () => void; onSaved: () => void;
}) {
  const [form] = Form.useForm();
  const [fileList, setFileList] = useState<File[]>([]);
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (values: Record<string, string>) => {
    if (!skill || fileList.length === 0) { message.warning('请上传 Skill 包'); return; }
    setSaving(true);
    try {
      await userSkillsApi.publishVersion(skill.id, values.changelog, fileList[0]);
      message.success('版本发布成功');
      form.resetFields();
      setFileList([]);
      onSaved();
      onClose();
    } catch { message.error('发布失败'); }
    setSaving(false);
  };

  return (
    <Drawer title={`发布新版本 — ${skill?.name}`} open={open} onClose={onClose} width={480} rootClassName="dc-fast-motion">
      <Form form={form} layout="vertical" onFinish={handleSubmit}>
        <Form.Item label="更新说明" name="changelog" rules={[{ required: true }]}>
          <Input.TextArea rows={3} placeholder="描述本次更新内容..." />
        </Form.Item>
        <Form.Item label="Skill 包（ZIP）" required>
          <Upload.Dragger accept=".zip" maxCount={1} beforeUpload={(file) => { setFileList([file]); return false; }} onRemove={() => setFileList([])}>
            <p><UploadOutlined style={{ fontSize: 24 }} /></p>
            <p>点击或拖拽上传 ZIP 包</p>
          </Upload.Dragger>
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={saving} block>发布</Button>
      </Form>
    </Drawer>
  );
}

// ===== 版本历史 Modal =====
function VersionHistoryModal({ skill, open, onClose }: {
  skill: Skill | null; open: boolean; onClose: () => void;
}) {
  const [versions, setVersions] = useState<SkillVersion[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (open && skill) {
      setLoading(true);
      userSkillsApi.versions(skill.id).then(setVersions).catch(() => {}).finally(() => setLoading(false));
    }
  }, [open, skill]);

  return (
    <Modal title={`版本历史 — ${skill?.name}`} open={open} onCancel={onClose} footer={null} width={520} rootClassName="dc-fast-motion">
      {loading ? <Spin style={{ display: 'block', margin: '40px auto' }} /> : (
        <List dataSource={versions} renderItem={(v) => (
          <List.Item key={v.version}>
            <List.Item.Meta
              title={<Space><Tag>v{v.version}</Tag><Typography.Text>{v.changelog}</Typography.Text></Space>}
              description={new Date(v.published_at).toLocaleString()}
            />
          </List.Item>
        )} />
      )}
    </Modal>
  );
}

// ===== My Skills Tab =====
function MySkillsTab() {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [loading, setLoading] = useState(true);
  const [createOpen, setCreateOpen] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [versionDrawerOpen, setVersionDrawerOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [selectedSkill, setSelectedSkill] = useState<Skill | null>(null);
  const [createForm] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setSkills(await userSkillsApi.list());
    } catch {
      /* ignore */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    userSkillsApi
      .list()
      .then((data) => {
        if (!cancelled) setSkills(data);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleCreate = async (values: Record<string, unknown>) => {
    try {
      await userSkillsApi.create(values);
      message.success('Skill 已创建');
      setCreateOpen(false);
      createForm.resetFields();
      load();
    } catch { message.error('创建失败'); }
  };

  const handleDelete = async (id: number) => {
    try { await userSkillsApi.delete(id); message.success('已删除'); load(); }
    catch { message.error('删除失败'); }
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <>
      <div style={{ marginBottom: 16 }}>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>创建 Skill</Button>
      </div>
      {skills.length === 0 ? (
        <SkillEmptyState onAction={() => setCreateOpen(true)} actionText="创建第一个 Skill" />
      ) : (
        <div className="skills-grid">
          {skills.map((s) => (
            <SkillCard
              key={s.id}
              name={s.name}
              description={s.description}
              version={s.current_version}
              ownerTag={{ label: '我的', color: '#fa8c16', bg: 'rgba(250,140,22,0.1)' }}
              onClick={() => { setSelectedSkill(s); setDetailOpen(true); }}
              actions={
                <>
                  <Button type="link" size="small" icon={<UploadOutlined />} onClick={(e) => { e.stopPropagation(); setSelectedSkill(s); setVersionDrawerOpen(true); }}>发布版本</Button>
                  <Button type="link" size="small" icon={<HistoryOutlined />} onClick={(e) => { e.stopPropagation(); setSelectedSkill(s); setHistoryOpen(true); }}>版本历史</Button>
                  <Button type="link" size="small" danger icon={<DeleteOutlined />} onClick={(e) => { e.stopPropagation(); handleDelete(s.id); }}>删除</Button>
                </>
              }
            />
          ))}
        </div>
      )}

      <Modal title="创建 Skill" open={createOpen} onCancel={() => setCreateOpen(false)} onOk={() => createForm.submit()} okText="创建" rootClassName="dc-fast-motion">
        <Form form={createForm} layout="vertical" onFinish={handleCreate} style={{ marginTop: 16 }}>
          <Form.Item label="Skill 名称" name="name" rules={[{ required: true }]}><Input placeholder="my-skill" /></Form.Item>
          <Form.Item label="描述" name="description"><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>

      <SkillDetailDrawer open={detailOpen} onClose={() => { setDetailOpen(false); setSelectedSkill(null); }}
        title={selectedSkill?.name || ''} description={selectedSkill?.description} version={selectedSkill?.current_version} />
      <PublishVersionDrawer skill={selectedSkill} open={versionDrawerOpen}
        onClose={() => { setVersionDrawerOpen(false); setSelectedSkill(null); }} onSaved={load} />
      <VersionHistoryModal skill={selectedSkill} open={historyOpen} onClose={() => { setHistoryOpen(false); setSelectedSkill(null); }} />
    </>
  );
}

// ===== MCP 卡片 =====
function UserMcpCard({ mcp, onEdit, onDelete }: {
  mcp: Mcp; onEdit: () => void; onDelete: () => void;
}) {
  return (
    <div style={{ border: '1px solid #f0f0f0', borderRadius: 12, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
        <strong>{mcp.name}</strong>
        <span style={{ fontSize: 11, color: '#999' }}>{mcp.transport || 'stdio'}</span>
      </div>
      <p style={{ fontSize: 13, color: '#999', marginBottom: 12 }}>{mcp.description || '暂无描述'}</p>
      <div style={{ display: 'flex', gap: 8 }}>
        <Button type="link" size="small" onClick={onEdit}>编辑</Button>
        <Button type="link" size="small" danger icon={<DeleteOutlined />} onClick={onDelete}>删除</Button>
      </div>
    </div>
  );
}

// ===== My MCPs Tab =====
function MyMcpsTab() {
  const [mcps, setMcps] = useState<Mcp[]>([]);
  const [loading, setLoading] = useState(true);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedMcp, setSelectedMcp] = useState<Mcp | null>(null);
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setMcps(await userMcpsApi.list());
    } catch {
      /* ignore */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    userMcpsApi
      .list()
      .then((data) => {
        if (!cancelled) setMcps(data);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (drawerOpen && selectedMcp) {
      form.setFieldsValue({ name: selectedMcp.name, description: selectedMcp.description, transport: selectedMcp.transport });
    } else if (drawerOpen) {
      form.resetFields();
    }
  }, [drawerOpen, selectedMcp, form]);

  const handleSubmit = async (values: Record<string, unknown>) => {
    try {
      if (selectedMcp) {
        await userMcpsApi.update(selectedMcp.id, values);
        message.success('更新成功');
      } else {
        await userMcpsApi.create(values);
        message.success('MCP 已创建');
      }
      setDrawerOpen(false);
      setSelectedMcp(null);
      load();
    } catch { message.error(selectedMcp ? '更新失败' : '创建失败'); }
  };

  const handleDelete = async (id: number) => {
    try { await userMcpsApi.delete(id); message.success('已删除'); load(); }
    catch { message.error('删除失败'); }
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <>
      <div style={{ marginBottom: 16 }}>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => { setSelectedMcp(null); setDrawerOpen(true); }}>创建 MCP</Button>
      </div>
      {mcps.length === 0 ? (
        <div style={{ textAlign: 'center', padding: 40, color: '#999' }}>暂无自建 MCP</div>
      ) : (
        <div className="skills-grid">
          {mcps.map((m) => (
            <UserMcpCard key={m.id} mcp={m}
              onEdit={() => { setSelectedMcp(m); setDrawerOpen(true); }}
              onDelete={() => handleDelete(m.id)}
            />
          ))}
        </div>
      )}

      <Drawer title={selectedMcp ? `编辑 MCP — ${selectedMcp.name}` : '创建 MCP'} open={drawerOpen}
        onClose={() => { setDrawerOpen(false); setSelectedMcp(null); }} width={480} rootClassName="dc-fast-motion">
        <Form form={form} layout="vertical" onFinish={handleSubmit}>
          <Form.Item label="名称" name="name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item label="描述" name="description"><Input.TextArea rows={2} /></Form.Item>
          <Form.Item label="传输方式" name="transport" initialValue="stdio">
            <Select options={[
              { value: 'stdio', label: 'stdio（本地进程）' },
              { value: 'streamable_http', label: 'Streamable HTTP（远程）' },
              { value: 'sse', label: 'SSE（远程）' },
            ]} />
          </Form.Item>
          <Form.Item label="配置 (JSON)" name="config">
            <Input.TextArea rows={6} placeholder='{"command":"npx","args":["-y","..."]}' style={{ fontFamily: 'monospace', fontSize: 12 }} />
          </Form.Item>
          <Button type="primary" htmlType="submit" block>{selectedMcp ? '保存' : '创建'}</Button>
        </Form>
      </Drawer>
    </>
  );
}

// ===== 主页面 =====
export default function MyAssetsPage() {
  return (
    <div>
      <div style={{ marginBottom: 24 }}>
        <Typography.Title level={3} className="dc-page-title" style={{ marginBottom: 4 }}>
          我的资产
        </Typography.Title>
        <p style={{ margin: 0, color: '#999', fontSize: 14 }}>管理你自建的 Skill 和 MCP，可分享到广场供同事使用</p>
      </div>
      <Tabs defaultActiveKey="skills" items={[
        { key: 'skills', label: '我的 Skill', children: <MySkillsTab /> },
        { key: 'mcps', label: '我的 MCP', children: <MyMcpsTab /> },
      ]} />
    </div>
  );
}
