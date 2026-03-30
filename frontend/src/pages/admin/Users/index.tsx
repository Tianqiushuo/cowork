import { useState, useEffect } from 'react';
import { Card, Table, Button, Modal, Form, Input, Select, Space, Tag, message, Popconfirm } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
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
  const [modalOpen, setModalOpen] = useState(false);
  const [form] = Form.useForm();

  const load = async (p = page) => {
    setLoading(true);
    try { const res = await adminUsersApi.list(p, 20); setData(res.items); setTotal(res.total); } catch { /* ignore */ }
    setLoading(false);
  };

  useEffect(() => { load(); }, [page]);

  const handleCreate = async (values: Record<string, unknown>) => {
    try {
      await adminUsersApi.create(values);
      message.success(t('common.success'));
      setModalOpen(false);
      form.resetFields();
      load();
    } catch { message.error(t('common.error')); }
  };

  const handleDisable = async (id: number) => {
    await adminUsersApi.disable(id);
    message.success(t('common.success'));
    load();
  };

  const columns: ColumnsType<User> = [
    { title: t('common.name'), dataIndex: 'name', key: 'name' },
    { title: '邮箱', dataIndex: 'email', key: 'email' },
    { title: '角色', dataIndex: 'role', key: 'role', render: (r: string) => <Tag color={r === 'admin' ? 'red' : 'blue'}>{r}</Tag> },
    { title: t('common.status'), dataIndex: 'status', key: 'status', render: (s: string) => <Tag color={s === 'active' ? 'green' : 'default'}>{s}</Tag> },
    { title: '创建时间', dataIndex: 'created_at', key: 'created_at', render: (d: string) => new Date(d).toLocaleDateString() },
    { title: t('common.actions'), key: 'actions', render: (_: unknown, r: User) => (
      <Popconfirm title="确定禁用？" onConfirm={() => handleDisable(r.id)}>
        <Button size="small" danger>禁用</Button>
      </Popconfirm>
    )},
  ];

  return (
    <Card title={t('admin.users')} extra={<Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)}>{t('common.create')}</Button>}>
      <Table rowKey="id" columns={columns} dataSource={data} loading={loading} pagination={{ current: page, total, pageSize: 20, onChange: setPage }} />
      <Modal title="创建用户" open={modalOpen} onCancel={() => setModalOpen(false)} onOk={() => form.submit()}>
        <Form form={form} layout="vertical" onFinish={handleCreate}>
          <Form.Item label={t('common.name')} name="name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item label="邮箱" name="email" rules={[{ required: true, type: 'email' }]}><Input /></Form.Item>
          <Form.Item label="密码" name="password" rules={[{ required: true, min: 6 }]}><Input.Password /></Form.Item>
          <Form.Item label="角色" name="role" initialValue="user"><Select options={[{ value: 'user', label: '普通用户' }, { value: 'admin', label: '管理员' }]} /></Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}
