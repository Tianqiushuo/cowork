import { useState, useEffect } from 'react';
import { Card, Table, Tag, Empty, Tabs } from 'antd';
import { useTranslation } from 'react-i18next';
import { userReviewsApi } from '@/api/modules/user/reviews';
import type { ReviewRecord } from '@/api/types';
import type { ColumnsType } from 'antd/es/table';

const statusColors: Record<string, string> = { pending: 'processing', approved: 'success', rejected: 'error' };
const statusLabels: Record<string, string> = { pending: '审核中', approved: '已通过', rejected: '已拒绝' };

export default function UserReviewsPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<ReviewRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<string>('');

  useEffect(() => {
    setLoading(true);
    userReviewsApi.list(1, 50, status)
      .then((res) => setData(res.items))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [status]);

  const columns: ColumnsType<ReviewRecord> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 60 },
    { title: t('common.status'), dataIndex: 'status', key: 'status', render: (s: string) => <Tag color={statusColors[s]}>{statusLabels[s] || s}</Tag> },
    { title: '审核意见', dataIndex: 'review_comment', key: 'comment', render: (c: string) => c || '-' },
    { title: '提交时间', dataIndex: 'created_at', key: 'created_at', render: (d: string) => new Date(d).toLocaleDateString() },
    { title: '审核时间', dataIndex: 'reviewed_at', key: 'reviewed_at', render: (d: string | null) => d ? new Date(d).toLocaleDateString() : '-' },
  ];

  return (
    <div>
      <h2>我的审核</h2>
      <Card>
        <Tabs activeKey={status} onChange={setStatus}>
          <Tabs.TabPane tab="全部" key="" />
          <Tabs.TabPane tab="审核中" key="pending" />
          <Tabs.TabPane tab="已通过" key="approved" />
          <Tabs.TabPane tab="已拒绝" key="rejected" />
        </Tabs>
        <Table rowKey="id" columns={columns} dataSource={data} loading={loading} pagination={false} />
      </Card>
    </div>
  );
}
