import { useState, useEffect, useCallback, useRef } from 'react';
import { Card, Row, Col, Button, Modal, Form, Input, Switch, InputNumber, Tag, message, Empty, Spin, Popconfirm, Drawer, Descriptions, Badge, Space, Divider, Typography, Select, Radio } from 'antd';
import { adminPermissionsApi } from '@/api/modules/admin/permissions';
import { PlusOutlined, DeleteOutlined, EditOutlined, AppstoreOutlined, CheckCircleOutlined, ExclamationCircleOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { adminModelsApi } from '@/api/modules/admin/models';
import { adminUsersApi } from '@/api/modules/admin/users';
import type { ModelProvider, ModelEntry, User } from '@/api/types';
import DepartmentTreeSelect from '@/components/DepartmentTreeSelect';
import { loadDeptOrgTreeOnce } from '@/api/modules/user/hrmSysDept';
import type { HrmSysDeptOrgNode } from '@/api/modules/user/hrmSysDept';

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

function userPickerLabel(u: User) {
  const code = (u.user_code || '').trim();
  const name = (u.name || '').trim();
  if (code && name) return `${code} · ${name}`;
  return code || name || `用户 #${u.id}`;
}

/** 平台用户多选：选项展示工号 user_code，值为 user.id（与权限校验一致） */
function PlatformUserMultiSelect({
  value,
  onChange,
  placeholder = '搜索工号或姓名',
}: {
  value: number[];
  onChange: (ids: number[]) => void;
  placeholder?: string;
}) {
  const [options, setOptions] = useState<{ value: number; label: string }[]>([]);
  const searchTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const mergeFromUsers = useCallback((users: User[]) => {
    setOptions((prev) => {
      const m = new Map(prev.map((o) => [o.value, o.label]));
      for (const u of users) {
        m.set(u.id, userPickerLabel(u));
      }
      return Array.from(m.entries()).map(([v, label]) => ({ value: v, label }));
    });
  }, []);

  useEffect(() => () => {
    if (searchTimer.current) clearTimeout(searchTimer.current);
  }, []);

  const valueKey = value.join(',');
  useEffect(() => {
    if (!value.length) return;
    let cancelled = false;
    adminUsersApi
      .list(1, 500)
      .then((res) => {
        if (cancelled) return;
        mergeFromUsers(res.items);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [valueKey, mergeFromUsers]);

  useEffect(() => {
    setOptions((prev) => {
      const m = new Map(prev.map((o) => [o.value, o.label]));
      let changed = false;
      for (const id of value) {
        if (!m.has(id)) {
          m.set(id, `用户 #${id}`);
          changed = true;
        }
      }
      if (!changed) return prev;
      return Array.from(m.entries()).map(([v, label]) => ({ value: v, label }));
    });
  }, [valueKey]);

  const onSearch = (q: string) => {
    if (searchTimer.current) clearTimeout(searchTimer.current);
    searchTimer.current = setTimeout(() => {
      adminUsersApi
        .list(1, 100, undefined, q.trim() || undefined)
        .then((res) => mergeFromUsers(res.items))
        .catch(() => {});
    }, 280);
  };

  return (
    <Select
      mode="multiple"
      allowClear
      showSearch
      filterOption={false}
      placeholder={placeholder}
      value={value}
      onChange={(v) => onChange((v as number[]) || [])}
      options={options}
      onSearch={onSearch}
      style={{ width: '100%' }}
      optionFilterProp="label"
    />
  );
}

async function replaceModelEntryPermissions(
  entryId: number,
  scope: 'all' | 'scoped',
  deptIds: string[],
  userIds: number[],
) {
  const rows = await adminPermissionsApi.query('model_entry', entryId);
  const mine = rows.filter((p) => p.asset_id === entryId);
  await Promise.all(mine.map((p) => adminPermissionsApi.revoke(p.id)));
  if (scope !== 'scoped') return;
  if (deptIds.length === 0 && userIds.length === 0) {
    throw new Error('empty_scope');
  }
  for (const d of deptIds) {
    await adminPermissionsApi.grant({
      asset_type: 'model_entry',
      asset_id: entryId,
      grantee_type: 'department',
      grantee_id: d,
    });
  }
  for (const u of userIds) {
    await adminPermissionsApi.grant({
      asset_type: 'model_entry',
      asset_id: entryId,
      grantee_type: 'user',
      grantee_id: String(u),
    });
  }
}

function parsePermissionsToScope(rows: { asset_id: number; grantee_type: string; grantee_id: string }[], entryId: number) {
  const mine = rows.filter((p) => p.asset_id === entryId);
  if (mine.length === 0) {
    return { scope: 'all' as const, deptIds: [] as string[], userIds: [] as number[] };
  }
  const deptIds = mine
    .filter((p) => p.grantee_type === 'department')
    .map((p) => String(p.grantee_id || '').trim())
    .filter(Boolean);
  const userIds = mine
    .filter((p) => p.grantee_type === 'user')
    .map((p) => Number(p.grantee_id))
    .filter((n) => !Number.isNaN(n));
  const hasAll = mine.some((p) => p.grantee_type === 'all');
  if (hasAll && deptIds.length === 0 && userIds.length === 0) {
    return { scope: 'all' as const, deptIds: [] as string[], userIds: [] as number[] };
  }
  if (deptIds.length === 0 && userIds.length === 0) {
    return { scope: 'all' as const, deptIds: [] as string[], userIds: [] as number[] };
  }
  return { scope: 'scoped' as const, deptIds, userIds };
}

/** 可见范围控件（列表项与添加表单共用，避免重复大块 UI） */
function ModelScopeFields({
  scope,
  onScopeChange,
  deptIds,
  onDeptIdsChange,
  userIds,
  onUserIdsChange,
  deptOrgTree,
  deptLoading,
  deptLabel,
}: {
  scope: 'all' | 'scoped';
  onScopeChange: (v: 'all' | 'scoped') => void;
  deptIds: string[];
  onDeptIdsChange: (v: string[]) => void;
  userIds: number[];
  onUserIdsChange: (v: number[]) => void;
  deptOrgTree: HrmSysDeptOrgNode[] | undefined;
  deptLoading: boolean;
  deptLabel: string;
}) {
  return (
    <div>
      <Radio.Group
        value={scope}
        onChange={(e) => onScopeChange(e.target.value)}
        optionType="button"
        buttonStyle="solid"
        size="small"
      >
        <Radio.Button value="all">全部可见</Radio.Button>
        <Radio.Button value="scoped">指定范围</Radio.Button>
      </Radio.Group>
      {scope === 'scoped' && (
        <div style={{ marginTop: 12, display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div>
            <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 6 }}>
              {deptLabel}
            </Typography.Text>
            <DepartmentTreeSelect
              orgTree={deptOrgTree}
              loading={deptLoading}
              value={deptIds}
              onChange={(v) => onDeptIdsChange(v || [])}
              placeholder="选择部门（可多选）"
            />
          </div>
          <div>
            <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 6 }}>
              用户（工号）
            </Typography.Text>
            <PlatformUserMultiSelect value={userIds} onChange={onUserIdsChange} />
          </div>
        </div>
      )}
    </div>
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
  const { t } = useTranslation();
  const [addForm] = Form.useForm();
  const [adding, setAdding] = useState(false);
  const [deptOrgTree, setDeptOrgTree] = useState<HrmSysDeptOrgNode[] | undefined>(undefined);
  const [deptLoading, setDeptLoading] = useState(false);
  const [newScope, setNewScope] = useState<'all' | 'scoped'>('all');
  const [newDeptIds, setNewDeptIds] = useState<string[]>([]);
  const [newUserIds, setNewUserIds] = useState<number[]>([]);

  /** 当前选中的已添加模型，用于底部统一编辑可见范围 */
  const [selectedEntryId, setSelectedEntryId] = useState<number | null>(null);
  const [permScope, setPermScope] = useState<'all' | 'scoped'>('all');
  const [permDeptIds, setPermDeptIds] = useState<string[]>([]);
  const [permUserIds, setPermUserIds] = useState<number[]>([]);
  const [permLoading, setPermLoading] = useState(false);
  const [permSaving, setPermSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setDeptLoading(true);
    loadDeptOrgTreeOnce()
      .then((tree) => setDeptOrgTree(tree))
      .catch(() => setDeptOrgTree([]))
      .finally(() => setDeptLoading(false));
  }, [open]);

  useEffect(() => {
    if (!open) {
      setNewScope('all');
      setNewDeptIds([]);
      setNewUserIds([]);
      setSelectedEntryId(null);
      setPermScope('all');
      setPermDeptIds([]);
      setPermUserIds([]);
    }
  }, [open]);

  const entryIdsKey = entries.map((e) => e.id).join(',');
  useEffect(() => {
    if (!open) return;
    const ids = entries.map((e) => e.id);
    if (ids.length === 0) {
      setSelectedEntryId(null);
      return;
    }
    const idSet = new Set(ids);
    setSelectedEntryId((prev) => {
      if (prev != null && idSet.has(prev)) return prev;
      return ids[0];
    });
  }, [open, entryIdsKey]);

  const loadEntryPermissions = useCallback(async (entryId: number) => {
    setPermLoading(true);
    try {
      const rows = await adminPermissionsApi.query('model_entry', entryId);
      const parsed = parsePermissionsToScope(rows, entryId);
      setPermScope(parsed.scope);
      setPermDeptIds(parsed.deptIds);
      setPermUserIds(parsed.userIds);
    } catch {
      setPermScope('all');
      setPermDeptIds([]);
      setPermUserIds([]);
    }
    setPermLoading(false);
  }, []);

  useEffect(() => {
    if (!open || selectedEntryId == null) return;
    void loadEntryPermissions(selectedEntryId);
  }, [open, selectedEntryId, loadEntryPermissions]);

  const handleSaveEntryVisibility = async () => {
    if (selectedEntryId == null) return;
    if (permScope === 'scoped' && permDeptIds.length === 0 && permUserIds.length === 0) {
      message.warning('请至少选择一个部门或用户');
      return;
    }
    setPermSaving(true);
    try {
      await replaceModelEntryPermissions(
        selectedEntryId,
        permScope,
        permDeptIds,
        permUserIds,
      );
      message.success('可见范围已保存');
      await loadEntryPermissions(selectedEntryId);
      onSaved();
    } catch (e) {
      if (e instanceof Error && e.message === 'empty_scope') {
        message.warning('请至少选择一个部门或用户');
      } else {
        message.error('保存失败');
      }
    }
    setPermSaving(false);
  };

  const handleAdd = async (values: Record<string, unknown>) => {
    if (!provider) return;
    if (newScope === 'scoped' && newDeptIds.length === 0 && newUserIds.length === 0) {
      message.warning('指定范围时请至少选择一个部门或用户，或改选「全部可见」');
      return;
    }
    setAdding(true);
    try {
      const created = await adminModelsApi.createEntry(provider.id, values);
      if (newScope === 'scoped') {
        try {
          await replaceModelEntryPermissions(created.id, 'scoped', newDeptIds, newUserIds);
        } catch {
          message.warning('模型已添加，但可见范围保存失败，请在列表中重新保存');
        }
      }
      message.success('模型已添加');
      addForm.resetFields();
      setNewScope('all');
      setNewDeptIds([]);
      setNewUserIds([]);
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

  const deptLabel = t('workspace.select_departments');

  return (
    <Drawer
      title={`管理模型 — ${provider?.display_name}`}
      open={open}
      onClose={onClose}
      width={600}
      styles={{ body: { paddingTop: 12 } }}
    >
      <Typography.Title level={5} style={{ marginTop: 0, marginBottom: 12 }}>
        已添加的模型
      </Typography.Title>
      {entries.length === 0 ? (
        <Empty description="暂无模型，请在下方添加" style={{ marginBottom: 20 }} />
      ) : (
        <div style={{ marginBottom: 16 }}>
          {entries.map((entry) => {
            const selected = selectedEntryId === entry.id;
            return (
              <div
                key={entry.id}
                role="button"
                tabIndex={0}
                onClick={() => setSelectedEntryId(entry.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    setSelectedEntryId(entry.id);
                  }
                }}
                style={{
                  border: `1px solid ${
                    selected
                      ? 'var(--ant-color-primary, #1677ff)'
                      : 'var(--ant-color-border-secondary, #f0f0f0)'
                  }`,
                  borderRadius: 10,
                  padding: '12px 14px',
                  marginBottom: 10,
                  cursor: 'pointer',
                  background: selected
                    ? 'var(--ant-color-primary-bg, #e6f4ff)'
                    : undefined,
                  outline: 'none',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <Space wrap size={[6, 4]} align="center">
                      <Typography.Text strong ellipsis={{ tooltip: entry.display_name }}>
                        {entry.display_name}
                      </Typography.Text>
                      <Tag style={{ fontSize: 11, margin: 0 }}>{entry.model_key}</Tag>
                      {entry.is_default ? <Tag color="green" style={{ fontSize: 11, margin: 0 }}>默认</Tag> : null}
                    </Space>
                    {entry.context_length ? (
                      <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 4 }}>
                        上下文 {entry.context_length.toLocaleString()} tokens
                      </Typography.Text>
                    ) : null}
                  </div>
                  <Popconfirm title="确定删除？" onConfirm={() => void handleDelete(entry.id)}>
                    <Button
                      type="text"
                      danger
                      size="small"
                      icon={<DeleteOutlined />}
                      aria-label="删除"
                      onClick={(e) => e.stopPropagation()}
                    />
                  </Popconfirm>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {entries.length > 0 ? (
        <div
          style={{
            marginBottom: 20,
            padding: '14px 16px',
            background: 'var(--ant-color-fill-quaternary, #fafafa)',
            borderRadius: 10,
            border: '1px solid var(--ant-color-border-secondary, #f0f0f0)',
          }}
        >
          <Typography.Text strong style={{ display: 'block', marginBottom: 10 }}>
            可见范围
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 12 }}>
            先在上方的模型列表中选中一项，再设置部门与用户（并集）；修改后点击下方按钮保存。
          </Typography.Text>
          <Spin spinning={permLoading}>
            <ModelScopeFields
              scope={permScope}
              onScopeChange={setPermScope}
              deptIds={permDeptIds}
              onDeptIdsChange={setPermDeptIds}
              userIds={permUserIds}
              onUserIdsChange={setPermUserIds}
              deptOrgTree={deptOrgTree}
              deptLoading={deptLoading}
              deptLabel={deptLabel}
            />
            <Button
              type="primary"
              loading={permSaving}
              onClick={() => void handleSaveEntryVisibility()}
              style={{ marginTop: 14 }}
              block
            >
              保存可见范围
            </Button>
          </Spin>
        </div>
      ) : null}

      <Divider style={{ margin: '8px 0 16px' }} />
      <Typography.Title level={5} style={{ marginBottom: 12 }}>添加模型</Typography.Title>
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

        <Form.Item
          label="可见范围"
          extra="默认全部可见；选「指定范围」后可多选部门与用户（并集）"
        >
          <div
            style={{
              padding: '12px 14px',
              background: 'var(--ant-color-fill-quaternary, #fafafa)',
              borderRadius: 8,
            }}
          >
            <ModelScopeFields
              scope={newScope}
              onScopeChange={setNewScope}
              deptIds={newDeptIds}
              onDeptIdsChange={setNewDeptIds}
              userIds={newUserIds}
              onUserIdsChange={setNewUserIds}
              deptOrgTree={deptOrgTree}
              deptLoading={deptLoading}
              deptLabel={deptLabel}
            />
          </div>
        </Form.Item>

        <Button type="primary" htmlType="submit" loading={adding} block>
          添加模型
        </Button>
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
