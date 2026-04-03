import { useState, useEffect, useCallback } from 'react';
import { Card, Row, Col, Button, Modal, Form, Input, Switch, InputNumber, Tag, message, Empty, Spin, Popconfirm, Drawer, Descriptions, Badge, Space, Divider, List, Typography, Select } from 'antd';
import { PlusOutlined, DeleteOutlined, EditOutlined, AppstoreOutlined, CheckCircleOutlined, ExclamationCircleOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { adminModelsApi } from '@/api/modules/admin/models';
import type { ModelProvider, ModelEntry } from '@/api/types';

// Provider 状态计算
function getProviderStatus(p: ModelProvider, entries: ModelEntry[]) {
  const hasKey = !!p.api_key_encrypted;
  const hasModels = entries.length > 0;
  if (hasKey && hasModels) return { label: '可用（有模型）', color: '#52c41a', status: 'available' };
  if (hasKey) return { label: '已配置（无模型）', color: '#faad14', status: 'partial' };
  return { label: '未配置', color: '#d9d9d9', status: 'unconfigured' };
}

// Provider 卡片
function ProviderCard({ provider, entries, onEdit, onDelete, onManageModels }: {
  provider: ModelProvider;
  entries: ModelEntry[];
  onEdit: () => void;
  onDelete: () => void;
  onManageModels: () => void;
}) {
  const status = getProviderStatus(provider, entries);

  return (
    <Card
      hoverable
      style={{ borderRadius: 12, border: status.status === 'available' ? '1.5px solid #e6f4ff' : '1.5px solid #f0f0f0' }}
      bodyStyle={{ padding: '20px 20px 12px' }}
    >
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Typography.Text strong style={{ fontSize: 16 }}>{provider.display_name}</Typography.Text>
          <Tag color="blue" style={{ fontSize: 11, margin: 0 }}>自定义</Tag>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <span style={{ width: 8, height: 8, borderRadius: '50%', background: status.color, display: 'inline-block', boxShadow: status.status === 'available' ? '0 0 0 2px rgba(82,196,26,0.2)' : 'none' }} />
          <Typography.Text style={{ fontSize: 12, color: status.color }}>{status.label}</Typography.Text>
        </div>
      </div>

      {/* Info */}
      <div style={{ marginBottom: 16 }}>
        {[
          { label: '基础 URL', value: provider.api_endpoint || '默认端点' },
          { label: 'API 密钥', value: provider.api_key_encrypted ? '******' : '未设置' },
          { label: '模型', value: entries.length > 0 ? `${entries.length} 个模型` : '暂无模型' },
        ].map(({ label, value }) => (
          <div key={label} style={{ display: 'flex', gap: 8, marginBottom: 6 }}>
            <Typography.Text type="secondary" style={{ fontSize: 13, minWidth: 70 }}>{label}:</Typography.Text>
            <Typography.Text style={{ fontSize: 13 }} ellipsis={{ tooltip: value }}>{value}</Typography.Text>
          </div>
        ))}
      </div>

      <Divider style={{ margin: '8px 0' }} />

      {/* Actions */}
      <div style={{ display: 'flex', gap: 4 }}>
        <Button type="link" size="small" icon={<AppstoreOutlined />} onClick={onManageModels}>模型</Button>
        <Button type="link" size="small" icon={<EditOutlined />} onClick={onEdit}>设置</Button>
        <Popconfirm title="确定删除该供应商？" onConfirm={onDelete} okButtonProps={{ danger: true }}>
          <Button type="link" size="small" danger icon={<DeleteOutlined />}>删除供应商</Button>
        </Popconfirm>
      </div>
    </Card>
  );
}

// 模型管理 Drawer
function ModelManageDrawer({ provider, entries, open, onClose, onSaved }: {
  provider: ModelProvider | null;
  entries: ModelEntry[];
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [addForm] = Form.useForm();
  const [adding, setAdding] = useState(false);

  const handleAdd = async (values: Record<string, unknown>) => {
    if (!provider) return;
    setAdding(true);
    try {
      await adminModelsApi.createEntry(provider.id, values);
      message.success('模型已添加');
      addForm.resetFields();
      onSaved();
    } catch { message.error('添加失败'); }
    setAdding(false);
  };

  const handleDelete = async (entryId: number) => {
    try {
      await adminModelsApi.deleteEntry(entryId);
      message.success('已删除');
      onSaved();
    } catch { message.error('删除失败'); }
  };

  return (
    <Drawer title={`管理模型 — ${provider?.display_name}`} open={open} onClose={onClose} width={480}>
      <Typography.Title level={5}>已添加的模型</Typography.Title>
      {entries.length === 0 ? (
        <Empty description="暂无模型，请在下方添加" style={{ marginBottom: 24 }} />
      ) : (
        <List
          dataSource={entries}
          renderItem={(entry) => (
            <List.Item
              actions={[
                <Popconfirm key="del" title="确定删除？" onConfirm={() => handleDelete(entry.id)}>
                  <Button type="link" danger size="small" icon={<DeleteOutlined />} />
                </Popconfirm>
              ]}
            >
              <List.Item.Meta
                title={<Space>{entry.display_name}<Tag style={{ fontSize: 11 }}>{entry.model_key}</Tag>{entry.is_default && <Tag color="green">默认</Tag>}</Space>}
                description={entry.context_length ? `上下文: ${entry.context_length.toLocaleString()} tokens` : undefined}
              />
            </List.Item>
          )}
          style={{ marginBottom: 24 }}
        />
      )}

      <Divider />
      <Typography.Title level={5}>添加模型</Typography.Title>
      <Form form={addForm} layout="vertical" onFinish={handleAdd}>
        <Form.Item label="模型标识" name="model_key" rules={[{ required: true }]} extra="如 gpt-4o, qwen-max">
          <Input placeholder="gpt-4o" />
        </Form.Item>
        <Form.Item label="显示名称" name="display_name" rules={[{ required: true }]}>
          <Input placeholder="GPT-4o" />
        </Form.Item>
        <Form.Item label="上下文长度" name="context_length">
          <InputNumber style={{ width: '100%' }} placeholder="128000" />
        </Form.Item>
        <Form.Item label="设为默认" name="is_default" valuePropName="checked">
          <Switch />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={adding} block>添加模型</Button>
      </Form>
    </Drawer>
  );
}

// JSON 验证辅助函数
function parseGenerateConfig(value?: string): Record<string, unknown> | undefined {
  const trimmed = value?.trim();
  if (!trimmed) return undefined;
  const parsed = JSON.parse(trimmed);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('高级配置必须是 JSON 对象');
  }
  return parsed as Record<string, unknown>;
}

// 供应商配置 Drawer
function ProviderConfigDrawer({ provider, open, onClose, onSaved }: {
  provider: ModelProvider | null;
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form] = Form.useForm();
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [generateKwargsText, setGenerateKwargsText] = useState('');
  const [jsonError, setJsonError] = useState<string | null>(null);

  useEffect(() => {
    if (provider && open) {
      form.setFieldsValue({
        display_name: provider.display_name,
        api_endpoint: provider.api_endpoint,
        chat_model: provider.chat_model || 'OpenAIChatModel',
      });
      // 格式化 generate_kwargs 为 JSON 字符串
      if (provider.generate_kwargs && Object.keys(provider.generate_kwargs).length > 0) {
        setGenerateKwargsText(JSON.stringify(provider.generate_kwargs, null, 2));
        setAdvancedOpen(true);
      } else {
        setGenerateKwargsText('');
        setAdvancedOpen(false);
      }
      setJsonError(null);
    }
  }, [provider, open, form]);

  const handleSave = async (values: Record<string, unknown>) => {
    if (!provider) return;

    // 验证 JSON
    let generateKwargs: Record<string, unknown> | undefined;
    if (generateKwargsText.trim()) {
      try {
        generateKwargs = parseGenerateConfig(generateKwargsText);
        setJsonError(null);
      } catch (e) {
        setJsonError(e instanceof Error ? e.message : 'JSON 格式错误');
        return;
      }
    }

    setSaving(true);
    try {
      await adminModelsApi.updateProvider(provider.id, {
        ...values,
        generate_kwargs: generateKwargs,
      });
      message.success('保存成功');
      onSaved();
      onClose();
    } catch { message.error('保存失败'); }
    setSaving(false);
  };

  const handleTest = async () => {
    if (!provider) return;
    setTesting(true);
    try {
      const res = await adminModelsApi.testProvider(provider.id);
      if (res.success) message.success('连接成功');
      else message.error(`连接失败: ${res.message}`);
    } catch { message.error('测试失败'); }
    setTesting(false);
  };

  const handleTextChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setGenerateKwargsText(e.target.value);
    setJsonError(null);
  };

  return (
    <Drawer title={`设置 — ${provider?.display_name}`} open={open} onClose={onClose} width={520}
      extra={<Button onClick={handleTest} loading={testing}>测试连接</Button>}
    >
      <Form form={form} layout="vertical" onFinish={handleSave}>
        <Form.Item label="显示名称" name="display_name" rules={[{ required: true }]}>
          <Input />
        </Form.Item>
        <Form.Item label="基础 URL" name="api_endpoint" extra="留空使用默认端点">
          <Input placeholder="https://api.openai.com/v1" />
        </Form.Item>
        <Form.Item label="协议类型" name="chat_model">
          <Select options={[
            { value: 'OpenAIChatModel', label: 'OpenAI 兼容（大多数）' },
            { value: 'AnthropicChatModel', label: 'Anthropic 原生' },
            { value: 'GeminiChatModel', label: 'Google Gemini 原生' },
          ]} />
        </Form.Item>
        <Form.Item label="API Key" name="api_key" extra="留空则不修改现有密钥">
          <Input.Password placeholder="sk-..." />
        </Form.Item>

        {/* 高级配置折叠面板 */}
        <div style={{ marginTop: 16, marginBottom: 16, borderTop: '1px solid #f0f0f0', paddingTop: 16 }}>
          <Button
            type="link"
            onClick={() => setAdvancedOpen(!advancedOpen)}
            style={{ padding: 0, height: 'auto', marginBottom: advancedOpen ? 12 : 0 }}
          >
            {advancedOpen ? '▼' : '▶'} 高级配置
          </Button>

          {advancedOpen && (
            <div style={{ marginTop: 8 }}>
              <div style={{ marginBottom: 8 }}>
                <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                  生成参数 JSON，将传递给模型调用（如 thinking、temperature、max_tokens 等）
                </Typography.Text>
              </div>
              <Input.TextArea
                value={generateKwargsText}
                onChange={handleTextChange}
                rows={8}
                placeholder={`示例（启用 Anthropic 模型的 thinking 模式）：\n{\n  "thinking": {\n    "type": "enabled",\n    "budget_tokens": 1024\n  },\n  "temperature": 1.0\n}`}
                style={{
                  fontFamily: 'Monaco, "Courier New", monospace',
                  fontSize: 13,
                  borderColor: jsonError ? '#ff4d4f' : undefined,
                }}
              />
              {jsonError && (
                <div style={{ color: '#ff4d4f', fontSize: 13, marginTop: 4 }}>
                  {jsonError}
                </div>
              )}
            </div>
          )}
        </div>

        <Button type="primary" htmlType="submit" loading={saving} block>保存</Button>
      </Form>
    </Drawer>
  );
}

// 主页面
export default function ModelsPage() {
  const { t } = useTranslation();
  const [providers, setProviders] = useState<ModelProvider[]>([]);
  const [entries, setEntries] = useState<Record<number, ModelEntry[]>>({});
  const [loading, setLoading] = useState(true);
  const [addProviderOpen, setAddProviderOpen] = useState(false);
  const [configDrawerOpen, setConfigDrawerOpen] = useState(false);
  const [modelDrawerOpen, setModelDrawerOpen] = useState(false);
  const [selectedProvider, setSelectedProvider] = useState<ModelProvider | null>(null);
  const [addForm] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const ps = await adminModelsApi.listProviders();
      setProviders(ps);
      // Load entries for each provider
      const entriesMap: Record<number, ModelEntry[]> = {};
      await Promise.all(ps.map(async (p) => {
        try { entriesMap[p.id] = await adminModelsApi.listEntries(p.id); } catch { entriesMap[p.id] = []; }
      }));
      setEntries(entriesMap);
    } catch { /* ignore */ }
    setLoading(false);
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleCreateProvider = async (values: Record<string, unknown>) => {
    try {
      // 解析 generate_kwargs 字符串为 JSON 对象
      const payload: Record<string, unknown> = { ...values };
      if (values.generate_kwargs && typeof values.generate_kwargs === 'string') {
        const trimmed = (values.generate_kwargs as string).trim();
        if (trimmed) {
          try {
            const parsed = JSON.parse(trimmed);
            if (typeof parsed === 'object' && !Array.isArray(parsed)) {
              payload.generate_kwargs = parsed;
            } else {
              message.error('高级配置必须是 JSON 对象');
              return;
            }
          } catch {
            message.error('高级配置 JSON 格式错误');
            return;
          }
        } else {
          delete payload.generate_kwargs;
        }
      }
      await adminModelsApi.createProvider(payload);
      message.success('供应商已创建');
      setAddProviderOpen(false);
      addForm.resetFields();
      load();
    } catch { message.error('创建失败'); }
  };

  const handleDeleteProvider = async (id: number) => {
    try {
      await adminModelsApi.deleteProvider(id);
      message.success('已删除');
      load();
    } catch { message.error('删除失败'); }
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <div>
          <Typography.Title level={4} style={{ margin: 0 }}>LLM 模型管理</Typography.Title>
          <Typography.Text type="secondary">配置 AI 模型供应商和可用模型</Typography.Text>
        </div>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddProviderOpen(true)}>添加供应商</Button>
      </div>

      {providers.length === 0 ? (
        <Empty description="暂无 LLM 供应商，点击右上角添加" style={{ marginTop: 80 }} />
      ) : (
        <Row gutter={[16, 16]}>
          {providers.map((p) => (
            <Col xs={24} sm={12} lg={8} key={p.id}>
              <ProviderCard
                provider={p}
                entries={entries[p.id] || []}
                onEdit={() => { setSelectedProvider(p); setConfigDrawerOpen(true); }}
                onDelete={() => handleDeleteProvider(p.id)}
                onManageModels={() => { setSelectedProvider(p); setModelDrawerOpen(true); }}
              />
            </Col>
          ))}
        </Row>
      )}

      {/* 添加供应商 Modal */}
      <Modal title="添加 LLM 供应商" open={addProviderOpen} onCancel={() => setAddProviderOpen(false)} onOk={() => addForm.submit()} okText="创建" width={560}>
        <Form form={addForm} layout="vertical" onFinish={handleCreateProvider} style={{ marginTop: 16 }}>
          <Form.Item label="供应商标识" name="provider_key" rules={[{ required: true }]} extra="唯一标识，如 openai / dashscope / deepseek">
            <Input placeholder="openai" />
          </Form.Item>
          <Form.Item label="显示名称" name="display_name" rules={[{ required: true }]}>
            <Input placeholder="OpenAI" />
          </Form.Item>
          <Form.Item label="基础 URL" name="api_endpoint" extra="留空使用默认端点">
            <Input placeholder="https://api.openai.com/v1" />
          </Form.Item>
          <Form.Item label="协议类型" name="chat_model" initialValue="OpenAIChatModel">
            <Select options={[
              { value: 'OpenAIChatModel', label: 'OpenAI 兼容（大多数）' },
              { value: 'AnthropicChatModel', label: 'Anthropic 原生' },
              { value: 'GeminiChatModel', label: 'Google Gemini 原生' },
            ]} />
          </Form.Item>
          <Form.Item label="API Key" name="api_key">
            <Input.Password placeholder="sk-..." />
          </Form.Item>
          <Form.Item
            label="高级配置"
            name="generate_kwargs"
            extra="可选，生成参数 JSON，如启用 thinking 模式等"
          >
            <Input.TextArea
              rows={5}
              placeholder={`示例（启用 Anthropic 模型的 thinking 模式）：
{
  "thinking": {
    "type": "enabled",
    "budget_tokens": 1024
  }
}`}
              style={{ fontFamily: 'Monaco, "Courier New", monospace', fontSize: 13 }}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* 供应商设置 Drawer */}
      <ProviderConfigDrawer
        provider={selectedProvider}
        open={configDrawerOpen}
        onClose={() => setConfigDrawerOpen(false)}
        onSaved={load}
      />

      {/* 模型管理 Drawer */}
      <ModelManageDrawer
        provider={selectedProvider}
        entries={selectedProvider ? (entries[selectedProvider.id] || []) : []}
        open={modelDrawerOpen}
        onClose={() => setModelDrawerOpen(false)}
        onSaved={load}
      />
    </div>
  );
}
