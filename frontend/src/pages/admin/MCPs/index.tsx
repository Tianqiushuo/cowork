import { useState, useEffect, useCallback } from 'react';
import { Row, Col, Card, Button, Tag, Modal, Form, Input, Select, message, Empty, Spin, Popconfirm, Drawer, Space, Typography, Divider, Badge } from 'antd';
import { PlusOutlined, DeleteOutlined, EditOutlined, ApiOutlined, LinkOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { adminMcpsApi } from '@/api/modules/admin/mcps';
import type { Mcp } from '@/api/types';

function McpCard({ mcp, onEdit, onDelete, onTest }: {
  mcp: Mcp; onEdit: () => void; onDelete: () => void; onTest: () => void;
}) {
  const isActive = mcp.status === 'active';
  const isRemote = mcp.transport === 'streamable_http' || mcp.transport === 'sse';

  return (
    <Card hoverable style={{ borderRadius: 12, border: isActive ? '1.5px solid #e6f4ff' : '1.5px solid #f0f0f0', height: '100%' }}
      bodyStyle={{ padding: '20px 20px 12px', display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div style={{ flex: 1 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
          <Space>
            <Typography.Text strong style={{ fontSize: 15 }}>{mcp.name}</Typography.Text>
            <Tag color={isRemote ? 'cyan' : 'geekblue'} style={{ fontSize: 11 }}>
              {isRemote ? <><LinkOutlined /> 远程</> : <><ApiOutlined /> 本地</>}
            </Tag>
          </Space>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: isActive ? '#52c41a' : '#d9d9d9', display: 'inline-block' }} />
            <Typography.Text style={{ fontSize: 12, color: isActive ? '#52c41a' : '#999' }}>{isActive ? '可用' : '已禁用'}</Typography.Text>
          </div>
        </div>
        <Typography.Text type="secondary" style={{ fontSize: 13, display: 'block', marginBottom: 12 }} ellipsis={{ tooltip: mcp.description }}>
          {mcp.description || '暂无描述'}
        </Typography.Text>
        <div style={{ display: 'flex', gap: 8 }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>传输方式:</Typography.Text>
          <Tag style={{ fontSize: 11 }}>{mcp.transport || 'stdio'}</Tag>
        </div>
      </div>
      <Divider style={{ margin: '8px 0' }} />
      <div style={{ display: 'flex', gap: 4 }}>
        <Button type="link" size="small" icon={<EditOutlined />} onClick={onEdit}>编辑</Button>
        <Button type="link" size="small" onClick={onTest}>测试连通</Button>
        <Popconfirm title="确定删除该 MCP？" onConfirm={onDelete} okButtonProps={{ danger: true }}>
          <Button type="link" size="small" danger icon={<DeleteOutlined />}>删除</Button>
        </Popconfirm>
      </div>
    </Card>
  );
}

function McpFormDrawer({ mcp, open, onClose, onSaved }: {
  mcp: Mcp | null; open: boolean; onClose: () => void; onSaved: () => void;
}) {
  const [form] = Form.useForm();
  const [saving, setSaving] = useState(false);
  const isEdit = !!mcp;

  useEffect(() => {
    if (open && mcp) {
      form.setFieldsValue({
        name: mcp.name, description: mcp.description, transport: mcp.transport,
        config: mcp.config ? JSON.stringify(mcp.config, null, 2) : '',
      });
    } else if (open) {
      form.resetFields();
    }
  }, [open, mcp, form]);

  const handleSubmit = async (values: Record<string, string>) => {
    setSaving(true);
    try {
      let config = {};
      if (values.config) {
        try { config = JSON.parse(values.config); } catch { message.error('配置 JSON 格式错误'); setSaving(false); return; }
      }
      const data = { ...values, config };
      if (isEdit) {
        await adminMcpsApi.update(mcp!.id, data);
        message.success('更新成功');
      } else {
        await adminMcpsApi.create(data);
        message.success('MCP 已创建');
      }
      onSaved();
      onClose();
    } catch { message.error(isEdit ? '更新失败' : '创建失败'); }
    setSaving(false);
  };

  return (
    <Drawer title={isEdit ? `编辑 MCP — ${mcp?.name}` : '创建全局 MCP'} open={open} onClose={onClose} width={520}>
      <Form form={form} layout="vertical" onFinish={handleSubmit}>
        <Form.Item label="名称" name="name" rules={[{ required: true }]}>
          <Input placeholder="my-mcp-server" />
        </Form.Item>
        <Form.Item label="描述" name="description">
          <Input.TextArea rows={2} placeholder="MCP 服务功能描述..." />
        </Form.Item>
        <Form.Item label="传输方式" name="transport" initialValue="stdio">
          <Select options={[
            { value: 'stdio', label: 'stdio（本地进程）' },
            { value: 'streamable_http', label: 'Streamable HTTP（远程）' },
            { value: 'sse', label: 'SSE（远程）' },
          ]} />
        </Form.Item>
        <Form.Item label="配置 (JSON)" name="config"
          extra='stdio 示例: {"command":"npx","args":["-y","@modelcontextprotocol/server-xxx"],"env":{}}'>
          <Input.TextArea rows={8} placeholder='{"command": "npx", "args": [...]}' style={{ fontFamily: 'monospace', fontSize: 12 }} />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={saving} block>{isEdit ? '保存' : '创建'}</Button>
      </Form>
    </Drawer>
  );
}

export default function MCPsPage() {
  const { t } = useTranslation();
  const [mcps, setMcps] = useState<Mcp[]>([]);
  const [loading, setLoading] = useState(true);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedMcp, setSelectedMcp] = useState<Mcp | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try { setMcps(await adminMcpsApi.list()); } catch { /* ignore */ }
    setLoading(false);
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleDelete = async (id: number) => {
    try { await adminMcpsApi.delete(id); message.success('已删除'); load(); }
    catch { message.error('删除失败'); }
  };

  const handleTest = async (id: number) => {
    try {
      const res = await adminMcpsApi.test(id);
      if (res.success) message.success('连接成功');
      else message.error(`连接失败: ${res.message}`);
    } catch { message.error('测试失败'); }
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <div>
          <Typography.Title level={4} style={{ margin: 0 }}>全局 MCP 管理</Typography.Title>
          <Typography.Text type="secondary">管理企业级 MCP 服务，员工可在个人实例中安装使用</Typography.Text>
        </div>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => { setSelectedMcp(null); setDrawerOpen(true); }}>添加 MCP</Button>
      </div>

      {mcps.length === 0 ? <Empty description="暂无全局 MCP" style={{ marginTop: 80 }} /> : (
        <Row gutter={[16, 16]}>
          {mcps.map((m) => (
            <Col xs={24} sm={12} lg={8} xl={6} key={m.id}>
              <McpCard mcp={m}
                onEdit={() => { setSelectedMcp(m); setDrawerOpen(true); }}
                onDelete={() => handleDelete(m.id)}
                onTest={() => handleTest(m.id)}
              />
            </Col>
          ))}
        </Row>
      )}

      <McpFormDrawer mcp={selectedMcp} open={drawerOpen}
        onClose={() => { setDrawerOpen(false); setSelectedMcp(null); }} onSaved={load} />
    </div>
  );
}
