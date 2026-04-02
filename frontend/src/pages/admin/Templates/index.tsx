import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Card, Table, Button, Space, Tag, Image, message, Popconfirm } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminTemplatesApi } from '@/api/modules/admin/templates';
import { loadDeptOrgTreeOnce } from '@/api/modules/user/hrmSysDept';
import { loadTemplateFormDictsOnce } from '@/api/modules/user/sysDict';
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

  useEffect(() => {
    loadDeptOrgTreeOnce().catch(() => {
      /* 列表页不阻断；编辑页会再依赖缓存/重试 */
    });
    loadTemplateFormDictsOnce().catch(() => {
      /* 同上 */
    });
  }, []);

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
    { title: '模板名称', dataIndex: 'name', key: 'name', ellipsis: true, width: 160 },
    {
      title: '应用分类',
      dataIndex: 'display_category',
      key: 'display_category',
      width: 100,
      render: (_: string | null | undefined, record: Template) =>
        (record.display_category_name && record.display_category_name.trim()) ||
        record.display_category ||
        '—',
    },
    {
      title: '应用标签',
      dataIndex: 'display_tags',
      key: 'display_tags',
      width: 200,
      render: (_: string[] | null | undefined, record: Template) => {
        const tags = record.display_tags_name?.length ? record.display_tags_name : record.display_tags;
        return tags?.length ? (
          <Space size={[0, 4]} wrap>
            {tags.map((x) => (
              <Tag key={x}>{x}</Tag>
            ))}
          </Space>
        ) : (
          '—'
        );
      },
    },
    {
      title: '应用图标',
      key: 'display_icon',
      width: 88,
      align: 'center',
      render: (_: unknown, record: Template) => {
        const url = record.display_icon_url;
        if (!url) return '—';
        return (
          <Image
            src={url}
            alt=""
            width={40}
            height={40}
            style={{ objectFit: 'cover', borderRadius: 4, display: 'block' }}
            preview={false}
          />
        );
      },
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => <Tag color={statusColors[s]}>{s}</Tag>,
    },
    { title: '版本', dataIndex: 'current_version', key: 'version', width: 72, render: (v: number) => `v${v}` },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 120,
      render: (d: string) => new Date(d).toLocaleDateString(),
    },
    {
      title: t('common.actions'),
      key: 'actions',
      width: 220,
      fixed: 'right',
      render: (_: unknown, record: Template) => (
        <Space>
          <Button size="small" onClick={() => navigate(`/admin/templates/${record.id}/edit`)}>
            {t('common.edit')}
          </Button>
          {record.status === 'published' && (
            <Popconfirm title="确定下线？" onConfirm={() => handleOffline(record.id)}>
              <Button size="small" danger>
                下线
              </Button>
            </Popconfirm>
          )}
          <Popconfirm title="确定删除？" onConfirm={() => handleDelete(record.id)}>
            <Button size="small" danger>
              {t('common.delete')}
            </Button>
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
        scroll={{ x: 1280 }}
      />
    </Card>
  );
}
