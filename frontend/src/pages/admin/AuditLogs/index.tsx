import { useState, useEffect } from 'react';
import { Card, Table, Input, Tag } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminAuditLogsApi, type AuditLog } from '@/api/modules/admin/auditLogs';
import type { ColumnsType } from 'antd/es/table';

export default function AuditLogsPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<AuditLog[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);

  const load = async (p = page) => {
    setLoading(true);
    try { const res = await adminAuditLogsApi.list(p, 20); setData(res.items); setTotal(res.total); } catch { /* ignore */ }
    setLoading(false);
  };

  useEffect(() => { load(); }, [page]);

  const columns: ColumnsType<AuditLog> = [
    { title: '时间', dataIndex: 'created_at', key: 'created_at', width: 180, render: (d: string) => new Date(d).toLocaleString() },
    { title: '用户 ID', dataIndex: 'user_id', key: 'user_id', width: 80 },
    { title: '操作', dataIndex: 'action', key: 'action', render: (a: string) => <Tag>{a}</Tag> },
    { title: '对象类型', dataIndex: 'target_type', key: 'target_type' },
    { title: '对象 ID', dataIndex: 'target_id', key: 'target_id', width: 80 },
    { title: 'IP', dataIndex: 'ip_address', key: 'ip_address', width: 120 },
    { title: '详情', dataIndex: 'detail', key: 'detail', ellipsis: true, render: (d: Record<string, unknown>) => d ? JSON.stringify(d) : '-' },
  ];

  return (
    <Card title={t('admin.audit_logs')}>
      <Table rowKey="id" columns={columns} dataSource={data} loading={loading} pagination={{ current: page, total, pageSize: 20, onChange: setPage }} size="small" />
    </Card>
  );
}
