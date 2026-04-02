import { useState, useEffect } from 'react';
import {
  Card,
  Table,
  Tag,
  Button,
  Space,
  Modal,
  Input,
  message,
  Drawer,
  Descriptions,
  Image,
  Typography,
  Spin,
  Empty,
  Tabs,
} from 'antd';
import { useTranslation } from 'react-i18next';
import { adminReviewsApi } from '@/api/modules/admin/reviews';
import type { ReviewRecord, UserReviewDetail } from '@/api/types';
import { reviewTagsForDisplay } from '@/api/types';
import type { ColumnsType } from 'antd/es/table';

const statusColors: Record<string, string> = { pending: 'processing', approved: 'success', rejected: 'error' };
const statusLabels: Record<string, string> = { pending: '审核中', approved: '已通过', rejected: '已拒绝' };

function scopeLabel(
  type: string | null | undefined,
  ids: string[] | null | undefined,
  names?: string[] | null,
) {
  if (type === 'all') return '全公司';
  if (type === 'department') {
    const parts = (names?.length ? names : ids) || [];
    return `指定部门（${parts.length ? parts.join('、') : '—'}）`;
  }
  if (type === 'users') return `指定用户（${ids?.length ? ids.join('、') : '—'}）`;
  return type || '—';
}

export default function ReviewsPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<ReviewRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(false);
  const [rejectModal, setRejectModal] = useState<{ id: number } | null>(null);
  const [rejectComment, setRejectComment] = useState('');
  const [detailOpen, setDetailOpen] = useState(false);
  const [detail, setDetail] = useState<UserReviewDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const load = async (p = page, st = status) => {
    setLoading(true);
    try {
      const res = await adminReviewsApi.list(p, 20, st || undefined);
      setData(res.items);
      setTotal(res.total);
    } catch {
      /* ignore */
    }
    setLoading(false);
  };

  useEffect(() => {
    load(page, status);
  }, [page, status]);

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

  const openDetail = async (id: number) => {
    setDetailOpen(true);
    setDetail(null);
    setDetailLoading(true);
    try {
      const d = await adminReviewsApi.get(id);
      setDetail(d);
    } catch {
      message.error('加载详情失败');
      setDetailOpen(false);
    } finally {
      setDetailLoading(false);
    }
  };

  const columns: ColumnsType<ReviewRecord> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 72 },
    {
      title: '提交者',
      key: 'submitter',
      width: 120,
      ellipsis: true,
      render: (_: unknown, r: ReviewRecord) => r.submitter_name || `用户 #${r.submitter_id}`,
    },
    {
      title: '模板名称',
      dataIndex: 'name',
      key: 'name',
      ellipsis: true,
      render: (n: string | null | undefined) => n || '—',
    },
    {
      title: '应用分类',
      dataIndex: 'display_category',
      key: 'display_category',
      width: 100,
      render: (_: string | null | undefined, row: ReviewRecord) =>
        (row.display_category_name && row.display_category_name.trim()) ||
        row.display_category ||
        '—',
    },
    {
      title: '应用标签',
      dataIndex: 'display_tags',
      key: 'display_tags',
      width: 200,
      render: (_: unknown, row: ReviewRecord) => {
        const tags = reviewTagsForDisplay(row);
        return tags.length ? (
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
      dataIndex: 'display_icon_url',
      key: 'display_icon_url',
      width: 88,
      align: 'center',
      render: (url: string | null | undefined) =>
        url ? (
          <Image src={url} alt="" width={40} height={40} style={{ objectFit: 'cover', borderRadius: 4 }} />
        ) : (
          '—'
        ),
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      key: 'status',
      width: 96,
      render: (s: string) => <Tag color={statusColors[s]}>{statusLabels[s] || s}</Tag>,
    },
    { title: '提交时间', dataIndex: 'created_at', key: 'created_at', width: 120, render: (d: string) => new Date(d).toLocaleString() },
    {
      title: '审核时间',
      dataIndex: 'reviewed_at',
      key: 'reviewed_at',
      width: 120,
      render: (d: string | null) => (d ? new Date(d).toLocaleString() : '—'),
    },
    { title: '审核意见', dataIndex: 'review_comment', key: 'comment', ellipsis: true, render: (c: string | null) => c || '—' },
    {
      title: t('common.actions'),
      key: 'actions',
      width: 200,
      fixed: 'right',
      render: (_: unknown, r: ReviewRecord) => (
        <Space size="small" wrap>
          <Button size="small" onClick={() => openDetail(r.id)}>
            详情
          </Button>
          {r.status === 'pending' && (
            <>
              <Button size="small" type="primary" onClick={() => handleApprove(r.id)}>
                通过
              </Button>
              <Button size="small" danger onClick={() => setRejectModal({ id: r.id })}>
                拒绝
              </Button>
            </>
          )}
        </Space>
      ),
    },
  ];

  return (
    <Card title={t('admin.reviews')}>
      <Tabs
        activeKey={status}
        onChange={(key) => {
          setStatus(key);
          setPage(1);
        }}
        style={{ marginBottom: 16 }}
      >
        <Tabs.TabPane tab="全部" key="" />
        <Tabs.TabPane tab="审核中" key="pending" />
        <Tabs.TabPane tab="已通过" key="approved" />
        <Tabs.TabPane tab="已拒绝" key="rejected" />
      </Tabs>
      <Table
        rowKey="id"
        columns={columns}
        dataSource={data}
        loading={loading}
        pagination={{ current: page, total, pageSize: 20, onChange: setPage }}
        locale={{ emptyText: <Empty description="暂无审核记录" /> }}
        scroll={{ x: 1320 }}
      />
      <Modal title="拒绝原因" open={!!rejectModal} onCancel={() => setRejectModal(null)} onOk={handleReject}>
        <Input.TextArea rows={3} value={rejectComment} onChange={(e) => setRejectComment(e.target.value)} placeholder="请输入拒绝原因" />
      </Modal>

      <Drawer
        title="审核提交详情"
        open={detailOpen}
        onClose={() => {
          setDetailOpen(false);
          setDetail(null);
        }}
        width={640}
        destroyOnClose
      >
        {detailLoading ? (
          <div style={{ padding: 48, textAlign: 'center' }}>
            <Spin />
          </div>
        ) : detail ? (
          <Descriptions
            column={1}
            bordered
            size="small"
            styles={{
              label: { minWidth: 120 },
              content: {
                width: 420,
                minWidth: 420,
                maxWidth: 420,
                overflowWrap: 'anywhere',
                wordBreak: 'break-word',
              },
            }}
          >
            <Descriptions.Item label="提交者">{detail.submitter_name || `用户 #${detail.submitter_id}`}</Descriptions.Item>
            <Descriptions.Item label="状态">
              <Tag color={statusColors[detail.status]}>{statusLabels[detail.status] || detail.status}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="源工作区名称">{detail.workspace_name || '—'}</Descriptions.Item>
            <Descriptions.Item label="源工作区 ID">{detail.source_workspace_id}</Descriptions.Item>
            <Descriptions.Item label="模板名称">{detail.name || '—'}</Descriptions.Item>
            <Descriptions.Item label={t('common.description')}>
              <Typography.Paragraph style={{ margin: 0 }}>{detail.description || '—'}</Typography.Paragraph>
            </Descriptions.Item>
            <Descriptions.Item label="应用分类">
              {(detail.display_category_name && detail.display_category_name.trim()) ||
                detail.display_category ||
                '—'}
            </Descriptions.Item>
            <Descriptions.Item label="应用标签">
              {(() => {
                const t = reviewTagsForDisplay(detail);
                return t.length ? t.map((x) => <Tag key={x}>{x}</Tag>) : '—';
              })()}
            </Descriptions.Item>
            <Descriptions.Item label="应用图标">
              {detail.display_icon_url ? (
                <Image src={detail.display_icon_url} alt="" width={80} style={{ borderRadius: 6 }} />
              ) : (
                '—'
              )}
            </Descriptions.Item>
            <Descriptions.Item label="展示排序">{detail.display_order ?? '—'}</Descriptions.Item>
            <Descriptions.Item label="应用链接">{detail.display_link || '—'}</Descriptions.Item>
            <Descriptions.Item label="欢迎内容">
              {detail.welcome_content ? (
                <Typography.Paragraph style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{detail.welcome_content}</Typography.Paragraph>
              ) : (
                '—'
              )}
            </Descriptions.Item>
            <Descriptions.Item label="示例问题">
              {detail.example_questions?.length ? (
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {detail.example_questions.map((q, i) => (
                    <li key={i}>
                      <strong>{q.title || '（无标题）'}</strong>
                      {q.content != null && q.content !== '' ? ` — ${q.content}` : ''}
                    </li>
                  ))}
                </ul>
              ) : (
                '—'
              )}
            </Descriptions.Item>
            <Descriptions.Item label="可见范围">
              {scopeLabel(
                detail.suggested_scope_type,
                detail.suggested_scope_ids || null,
                detail.suggested_scope_names || null,
              )}
            </Descriptions.Item>
            <Descriptions.Item label="部门 / 范围 ID">
              {detail.suggested_scope_ids?.length ? detail.suggested_scope_ids.join('、') : '—'}
            </Descriptions.Item>
            <Descriptions.Item label="工作区配置快照">
              <div style={{ maxWidth: '100%', maxHeight: 220, overflowX: 'auto', overflowY: 'auto' }}>
                <pre style={{ margin: 0, fontSize: 12, whiteSpace: 'pre', width: 'max-content', minWidth: '100%' }}>
                  {JSON.stringify(detail.config_snapshot ?? {}, null, 2)}
                </pre>
              </div>
            </Descriptions.Item>
            <Descriptions.Item label="Skill 快照">
              <div style={{ maxWidth: '100%', maxHeight: 180, overflowX: 'auto', overflowY: 'auto' }}>
                <pre style={{ margin: 0, fontSize: 12, whiteSpace: 'pre', width: 'max-content', minWidth: '100%' }}>
                  {JSON.stringify(detail.skill_snapshots ?? [], null, 2)}
                </pre>
              </div>
            </Descriptions.Item>
            <Descriptions.Item label="MCP 快照">
              <div style={{ maxWidth: '100%', maxHeight: 180, overflowX: 'auto', overflowY: 'auto' }}>
                <pre style={{ margin: 0, fontSize: 12, whiteSpace: 'pre', width: 'max-content', minWidth: '100%' }}>
                  {JSON.stringify(detail.mcp_snapshots ?? [], null, 2)}
                </pre>
              </div>
            </Descriptions.Item>
            <Descriptions.Item label="提交时间">{new Date(detail.created_at).toLocaleString()}</Descriptions.Item>
            {detail.reviewed_at && (
              <Descriptions.Item label="审核时间">{new Date(detail.reviewed_at).toLocaleString()}</Descriptions.Item>
            )}
            {detail.review_comment && <Descriptions.Item label="审核意见">{detail.review_comment}</Descriptions.Item>}
            {detail.result_template_id != null && (
              <Descriptions.Item label="上架模板 ID">{detail.result_template_id}</Descriptions.Item>
            )}
          </Descriptions>
        ) : null}
      </Drawer>
    </Card>
  );
}
