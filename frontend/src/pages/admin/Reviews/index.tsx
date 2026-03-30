import { useState, useEffect } from 'react';
import { Card, Table, Tag, Button, Space, Modal, Input, message, Drawer, Descriptions } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminReviewsApi } from '@/api/modules/admin/reviews';
import type { ReviewRecord } from '@/api/types';
import type { ColumnsType } from 'antd/es/table';

const statusColors: Record<string, string> = { pending: 'processing', approved: 'success', rejected: 'error' };
const statusLabels: Record<string, string> = { pending: '待审核', approved: '已通过', rejected: '已拒绝' };

export default function ReviewsPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<ReviewRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [rejectModal, setRejectModal] = useState<{ id: number } | null>(null);
  const [rejectComment, setRejectComment] = useState('');
  const [viewDrawer, setViewDrawer] = useState<any>(null);
  const [viewLoading, setViewLoading] = useState(false);

  const load = async (p = page) => {
    setLoading(true);
    try { const res = await adminReviewsApi.list(p, 20); setData(res.items); setTotal(res.total); } catch { /* ignore */ }
    setLoading(false);
  };

  useEffect(() => { load(); }, [page]);

  const handleApprove = async (id: number) => {
    await adminReviewsApi.approve(id);
    message.success('已通过');
    load();
  };

  const handleReject = async () => {
    if (!rejectModal) return;
    await adminReviewsApi.reject(rejectModal.id, rejectComment);
    message.success('已拒绝');
    setRejectModal(null);
    setRejectComment('');
    load();
  };

  const handleView = async (id: number) => {
    setViewLoading(true);
    try {
      const detail = await adminReviewsApi.get(id);
      setViewDrawer(detail);
    } catch {
      message.error('加载失败');
    } finally {
      setViewLoading(false);
    }
  };

  const columns: ColumnsType<ReviewRecord> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 60 },
    { title: '提交者', dataIndex: 'submitter_id', key: 'submitter_id' },
    { title: t('common.status'), dataIndex: 'status', key: 'status', render: (s: string) => <Tag color={statusColors[s]}>{statusLabels[s] || s}</Tag> },
    { title: '提交时间', dataIndex: 'created_at', key: 'created_at', render: (d: string) => new Date(d).toLocaleDateString() },
    { title: t('common.actions'), key: 'actions', render: (_: unknown, r: ReviewRecord) => (
      <Space>
        <Button size="small" onClick={() => handleView(r.id)}>查看</Button>
        {r.status === 'pending' && (
          <>
            <Button size="small" type="primary" onClick={() => handleApprove(r.id)}>通过</Button>
            <Button size="small" danger onClick={() => setRejectModal({ id: r.id })}>拒绝</Button>
          </>
        )}
        {r.status !== 'pending' && <span style={{ color: '#999' }}>{r.review_comment || '-'}</span>}
      </Space>
    ) },
  ];

  return (
    <Card title={t('admin.reviews')}>
      <Table rowKey="id" columns={columns} dataSource={data} loading={loading} pagination={{ current: page, total, pageSize: 20, onChange: setPage }} />
      <Modal title="拒绝原因" open={!!rejectModal} onCancel={() => setRejectModal(null)} onOk={handleReject}>
        <Input.TextArea rows={3} value={rejectComment} onChange={(e) => setRejectComment(e.target.value)} placeholder="请输入拒绝原因" />
      </Modal>

      <Drawer title="审核详情" open={!!viewDrawer} onClose={() => setViewDrawer(null)} width={600}>
        {viewDrawer && (
          <Descriptions column={1} bordered>
            <Descriptions.Item label="提交者">{viewDrawer.submitter_name || viewDrawer.submitter_id}</Descriptions.Item>
            <Descriptions.Item label="工作区">{viewDrawer.workspace_name || '-'}</Descriptions.Item>
            <Descriptions.Item label="模板名称">{viewDrawer.config_snapshot?.workspace_name || '-'}</Descriptions.Item>
            <Descriptions.Item label="描述">{viewDrawer.config_snapshot?.workspace_description || '-'}</Descriptions.Item>
            <Descriptions.Item label="可见范围">{viewDrawer.suggested_scope_type === 'all' ? '全公司' : '指定部门'}</Descriptions.Item>
            <Descriptions.Item label="状态"><Tag color={statusColors[viewDrawer.status]}>{statusLabels[viewDrawer.status]}</Tag></Descriptions.Item>
            <Descriptions.Item label="提交时间">{new Date(viewDrawer.created_at).toLocaleString()}</Descriptions.Item>
            {viewDrawer.reviewed_at && <Descriptions.Item label="审核时间">{new Date(viewDrawer.reviewed_at).toLocaleString()}</Descriptions.Item>}
            {viewDrawer.review_comment && <Descriptions.Item label="审核意见">{viewDrawer.review_comment}</Descriptions.Item>}
          </Descriptions>
        )}
      </Drawer>
    </Card>
  );
}
