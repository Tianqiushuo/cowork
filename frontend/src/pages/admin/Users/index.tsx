import { useState, useEffect } from 'react';
import { Card, Table, Button, Tag, message, Popconfirm, Modal, Form, Select, Space, Input } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminUsersApi } from '@/api/modules/admin/users';
import type { User } from '@/api/types';
import type { ColumnsType } from 'antd/es/table';

export default function UsersPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<User[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [roleModalOpen, setRoleModalOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<User | null>(null);
  const [roleForm] = Form.useForm();
  const [keyword, setKeyword] = useState('');
  const [searchDraft, setSearchDraft] = useState('');

  const load = async (p = page) => {
    setLoading(true);
    try {
      const res = await adminUsersApi.list(p, 20, undefined, keyword || undefined);
      setData(res.items);
      setTotal(res.total);
    } catch {
      /* ignore */
    }
    setLoading(false);
  };

  useEffect(() => {
    load();
  }, [page, keyword]);

  const handleDisable = async (id: number) => {
    await adminUsersApi.disable(id);
    message.success(t('common.success'));
    load();
  };

  const openRoleModal = (u: User) => {
    setEditingUser(u);
    roleForm.setFieldsValue({ role: u.role });
    setRoleModalOpen(true);
  };

  const handleRoleSubmit = async () => {
    try {
      const values = await roleForm.validateFields();
      if (!editingUser) return;
      await adminUsersApi.updateRole(editingUser.id, { role: values.role });
      message.success(t('common.success'));
      setRoleModalOpen(false);
      setEditingUser(null);
      load();
    } catch (e: unknown) {
      if (e && typeof e === 'object' && 'errorFields' in e) return;
      message.error(t('common.error'));
    }
  };

  const columns: ColumnsType<User> = [
    { title: '工号', dataIndex: 'user_code', key: 'user_code', render: (c: string | null | undefined) => c ?? '—' },
    { title: t('common.name'), dataIndex: 'name', key: 'name' },
    { title: '邮箱', dataIndex: 'email', key: 'email' },
    { title: '角色', dataIndex: 'role', key: 'role', render: (r: string) => <Tag color={r === 'admin' ? 'red' : 'blue'}>{r}</Tag> },
    { title: t('common.status'), dataIndex: 'status', key: 'status', render: (s: string) => <Tag color={s === 'active' ? 'green' : 'default'}>{s}</Tag> },
    { title: '创建时间', dataIndex: 'created_at', key: 'created_at', render: (d: string) => new Date(d).toLocaleDateString() },
    {
      title: t('common.actions'),
      key: 'actions',
      render: (_: unknown, r: User) => (
        <Space size="small">
          <Button size="small" onClick={() => openRoleModal(r)} disabled={r.status !== 'active'}>
            编辑角色
          </Button>
          <Popconfirm title="确定禁用？" onConfirm={() => handleDisable(r.id)}>
            <Button size="small" danger>
              禁用
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <Card title={t('admin.users')}>
      <p style={{ marginBottom: 16, color: '#666' }}>
        普通用户通过 IDTrust 登录自动创建；可调整角色或禁用账号。（降为普通用户时须至少保留一名管理员。）
      </p>
      <Space style={{ marginBottom: 16 }} wrap>
        <Input.Search
          allowClear
          placeholder="工号或姓名模糊查询"
          style={{ width: 280 }}
          value={searchDraft}
          onChange={(e) => {
            const v = e.target.value;
            setSearchDraft(v);
            if (!v) {
              setKeyword('');
              setPage(1);
            }
          }}
          onSearch={(v) => {
            setKeyword((v ?? '').trim());
            setPage(1);
          }}
        />
      </Space>
      <Table
        rowKey="id"
        columns={columns}
        dataSource={data}
        loading={loading}
        pagination={{ current: page, total, pageSize: 20, onChange: setPage }}
      />
      <Modal
        title="编辑角色"
        open={roleModalOpen}
        onCancel={() => {
          setRoleModalOpen(false);
          setEditingUser(null);
        }}
        onOk={handleRoleSubmit}
        destroyOnClose
      >
        <Form form={roleForm} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item label="用户">
            <span>{editingUser ? `${editingUser.name}（${editingUser.email}）` : ''}</span>
          </Form.Item>
          <Form.Item label="角色" name="role" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'user', label: '普通用户' },
                { value: 'admin', label: '管理员' },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}
