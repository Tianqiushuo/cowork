import { useState, useEffect } from 'react';
import { Card, Tree, Button, Modal, Form, Input, InputNumber, message, Empty, Spin } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { adminDepartmentsApi } from '@/api/modules/admin/departments';
import type { Department } from '@/api/types';

function toTreeNodes(depts: Department[]): { title: string; key: number; children?: ReturnType<typeof toTreeNodes> }[] {
  return depts.map((d) => ({ title: d.name, key: d.id, children: d.children?.length ? toTreeNodes(d.children) : undefined }));
}

export default function DepartmentsPage() {
  const { t } = useTranslation();
  const [tree, setTree] = useState<Department[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [selectedKey, setSelectedKey] = useState<number | null>(null);
  const [form] = Form.useForm();

  const load = async () => {
    setLoading(true);
    try { setTree(await adminDepartmentsApi.getTree()); } catch { /* ignore */ }
    setLoading(false);
  };

  useEffect(() => { load(); }, []);

  const handleCreate = async (values: Record<string, unknown>) => {
    try {
      await adminDepartmentsApi.create({ ...values, parent_id: selectedKey });
      message.success(t('common.success'));
      setModalOpen(false);
      form.resetFields();
      load();
    } catch { message.error(t('common.error')); }
  };

  const handleDelete = async () => {
    if (!selectedKey) return;
    try {
      await adminDepartmentsApi.delete(selectedKey);
      message.success(t('common.success'));
      setSelectedKey(null);
      load();
    } catch { message.error(t('common.error')); }
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <Card title={t('admin.departments')}
      extra={<>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)} style={{ marginRight: 8 }}>添加子部门</Button>
        {selectedKey && <Button danger onClick={handleDelete}>删除选中</Button>}
      </>}
    >
      {tree.length === 0 ? <Empty /> : (
        <Tree treeData={toTreeNodes(tree)} defaultExpandAll onSelect={(keys) => setSelectedKey(keys[0] as number || null)} />
      )}
      <Modal title="创建部门" open={modalOpen} onCancel={() => setModalOpen(false)} onOk={() => form.submit()}>
        <Form form={form} layout="vertical" onFinish={handleCreate}>
          <Form.Item label="部门名称" name="name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item label="排序" name="sort_order" initialValue={0}><InputNumber /></Form.Item>
          {selectedKey && <p style={{ color: '#999' }}>将创建在选中部门下</p>}
        </Form>
      </Modal>
    </Card>
  );
}
