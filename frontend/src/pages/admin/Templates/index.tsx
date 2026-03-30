import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Card, Table, Button, Space, Tag, message, Popconfirm } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminTemplatesApi } from '@/api/modules/admin/templates';
import type { Template } from '@/api/types';
import type { ColumnsType } from 'antd/es/table';

const statusColors: Record<string, string> = {
  draft: 'default', published: 'success', offline: 'warning', deleted: 'error',
};

export default function TemplatesList() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [data, setData] = useState<Template[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);

  const load = async (p = page) => {
    setLoading(true);
    try {
      const result = await adminTemplatesApi.list(p, 20);
      setData(result.items);
      setTotal(result.total);
    } catch {
      message.error('加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [page]);

  const handleDelete = async (id: number) => {
    await adminTemplatesApi.delete(id);
    message.success(t('common.success'));
    load();
  };

  const handleOffline = async (id: number) => {
    await adminTemplatesApi.offline(id);
    message.success(t('common.success'));
    load();
  };

  const columns: ColumnsType<Template> = [
    { title: t('common.name'), dataIndex: 'name', key: 'name' },
    { title: '分类', dataIndex: 'category', key: 'category' },
    { title: t('common.status'), dataIndex: 'status', key: 'status',
      render: (s: string) => <Tag color={statusColors[s]}>{s}</Tag>,
    },
    { title: '版本', dataIndex: 'current_version', key: 'version', render: (v: number) => `v${v}` },
    { title: '创建时间', dataIndex: 'created_at', key: 'created_at',
      render: (d: string) => new Date(d).toLocaleDateString(),
    },
    { title: t('common.actions'), key: 'actions',
      render: (_: unknown, record: Template) => (
        <Space>
          <Button size="small" onClick={() => navigate(`/admin/templates/${record.id}/edit`)}>
            {t('common.edit')}
          </Button>
          {record.status === 'published' && (
            <Popconfirm title="确定下线？" onConfirm={() => handleOffline(record.id)}>
              <Button size="small" danger>下线</Button>
            </Popconfirm>
          )}
          <Popconfirm title="确定删除？" onConfirm={() => handleDelete(record.id)}>
            <Button size="small" danger>{t('common.delete')}</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <Card title={t('admin.templates')}>
      <Table
        rowKey="id"
        columns={columns}
        dataSource={data}
        loading={loading}
        pagination={{ current: page, total, pageSize: 20, onChange: setPage }}
      />
    </Card>
  );
}
