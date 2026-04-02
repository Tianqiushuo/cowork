import { useState, useEffect } from 'react';
import {
  Card,
  Table,
  Tag,
  Empty,
  Tabs,
  Button,
  Drawer,
  Descriptions,
  Image,
  Space,
  Typography,
  message,
  Spin,
  Grid,
} from 'antd';
import { useTranslation } from 'react-i18next';
import { userReviewsApi } from '@/api/modules/user/reviews';
import type { ReviewRecord, UserReviewDetail } from '@/api/types';
import { reviewTagsForDisplay } from '@/api/types';
import type { ColumnsType } from 'antd/es/table';
import styles from './index.module.css';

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

function categoryDisplay(row: ReviewRecord) {
  return (
    (row.display_category_name && row.display_category_name.trim()) ||
    row.display_category ||
    '—'
  );
}

export default function UserReviewsPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<ReviewRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<string>('');
  const [detailOpen, setDetailOpen] = useState(false);
  const [detail, setDetail] = useState<UserReviewDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const screens = Grid.useBreakpoint();
  const isMobile = screens.md === false;

  const detailDescriptionsStyles = isMobile
    ? {
        label: { minWidth: 96 },
        content: {
          width: 'auto',
          minWidth: 0,
          maxWidth: '100%',
          overflowWrap: 'anywhere' as const,
          wordBreak: 'break-word' as const,
        },
      }
    : {
        label: { minWidth: 120 },
        content: {
          width: 420,
          minWidth: 420,
          maxWidth: 420,
          overflowWrap: 'anywhere' as const,
          wordBreak: 'break-word' as const,
        },
      };

  const snapshotContainerStyle = {
    maxWidth: '100%',
    maxHeight: isMobile ? 180 : 220,
    overflowX: 'auto' as const,
    overflowY: 'auto' as const,
  };

  const snapshotPreStyle = {
    margin: 0,
    fontSize: 12,
    whiteSpace: 'pre' as const,
    width: 'max-content',
    minWidth: '100%',
  };

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    userReviewsApi
      .list(1, 50, status || undefined)
      .then((res) => {
        if (!cancelled) setData(res.items);
      })
      .catch(() => {
        /* 列表失败时保持空表 */
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [status]);

  const openDetail = async (id: number) => {
    setDetailOpen(true);
    setDetail(null);
    setDetailLoading(true);
    try {
      const d = await userReviewsApi.get(id);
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
      render: (_: string | null | undefined, row: ReviewRecord) => categoryDisplay(row),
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
      width: 100,
      fixed: 'right',
      render: (_: unknown, r: ReviewRecord) => (
        <Button type="link" size="small" className={styles.tableLinkBtn} onClick={() => openDetail(r.id)}>
          查看详情
        </Button>
      ),
    },
  ];

  return (
    <div className={styles.page}>
      <Typography.Title level={3} className={`dc-page-title ${styles.title}`}>
        我的审核
      </Typography.Title>
      <Card
        className={styles.panel}
        styles={{
          body: { padding: isMobile ? 12 : 24 },
        }}
      >
        <Tabs
          className={styles.tabs}
          activeKey={status}
          onChange={setStatus}
          size={isMobile ? 'small' : 'middle'}
          tabBarStyle={{ marginBottom: isMobile ? 8 : 16 }}
        >
          <Tabs.TabPane tab="全部" key="" />
          <Tabs.TabPane tab="审核中" key="pending" />
          <Tabs.TabPane tab="已通过" key="approved" />
          <Tabs.TabPane tab="已拒绝" key="rejected" />
        </Tabs>
        {isMobile ? (
          <Spin spinning={loading}>
            {data.length === 0 && !loading ? (
              <Empty description="暂无审核记录" />
            ) : (
              <div className={styles.mobileStack}>
                {data.map((r) => {
                  const tagList = reviewTagsForDisplay(r);
                  return (
                  <Card key={r.id} size="small" className={styles.mobileCard} bordered>
                    <div className={styles.mobileTopRow}>
                      <div className={styles.mobileThumb}>
                        {r.display_icon_url ? (
                          <Image
                            src={r.display_icon_url}
                            alt=""
                            width={44}
                            height={44}
                            style={{ objectFit: 'cover', display: 'block' }}
                            preview={false}
                          />
                        ) : null}
                      </div>
                      <div className={styles.mobileHeadText}>
                        <div className={styles.mobileTitleBlock}>
                          <div className={styles.mobileTitle} title={r.name || undefined}>
                            {r.name || '—'}
                          </div>
                          <div className={styles.mobileStatusRow}>
                            <Tag color={statusColors[r.status]} style={{ margin: 0 }}>
                              {statusLabels[r.status] || r.status}
                            </Tag>
                          </div>
                        </div>
                      </div>
                    </div>
                    <div className={styles.mobileCardRest}>
                      <div className={styles.mobileFieldRow}>
                        <span className={styles.mobileFieldLabelInline}>应用分类</span>
                        <span className={styles.mobileFieldValueInline}>{categoryDisplay(r)}</span>
                      </div>
                      <div className={styles.mobileFieldRow}>
                        <span className={styles.mobileFieldLabelInline}>应用标签</span>
                        <div className={styles.mobileFieldBody}>
                          {tagList.length > 0 ? (
                            <div className={styles.mobileTags}>
                              {tagList.map((x, i) => (
                                <Tag key={`${i}-${x}`} title={x}>
                                  {x}
                                </Tag>
                              ))}
                            </div>
                          ) : (
                            <span className={styles.mobileFieldPlaceholder}>—</span>
                          )}
                        </div>
                      </div>
                      <div className={styles.mobileMeta}>
                        <div className={styles.mobileMetaTopRow}>
                          <div className={styles.mobileSubmitDate}>
                            提交日期：{new Date(r.created_at).toLocaleString()}
                          </div>
                          <Button
                            type="link"
                            size="small"
                            className={styles.mobileDetailBtn}
                            onClick={() => openDetail(r.id)}
                          >
                            查看详情
                          </Button>
                        </div>
                        {r.reviewed_at ? (
                          <div className={styles.mobileMetaLine}>
                            审核：{new Date(r.reviewed_at).toLocaleString()}
                          </div>
                        ) : null}
                        {r.review_comment ? (
                          <div className={styles.mobileMetaLine}>
                            意见：{r.review_comment}
                          </div>
                        ) : null}
                      </div>
                    </div>
                  </Card>
                  );
                })}
              </div>
            )}
          </Spin>
        ) : (
          <Table
            className={styles.table}
            rowKey="id"
            columns={columns}
            dataSource={data}
            loading={loading}
            pagination={false}
            locale={{ emptyText: <Empty description="暂无审核记录" /> }}
            scroll={{ x: 1200 }}
          />
        )}
      </Card>

      <Drawer
        title="审核提交详情"
        open={detailOpen}
        onClose={() => {
          setDetailOpen(false);
          setDetail(null);
        }}
        width={isMobile ? '100%' : 640}
        styles={{ body: { padding: isMobile ? 12 : 24 } }}
        classNames={{ body: styles.drawerBody }}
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
            styles={detailDescriptionsStyles}
          >
            <Descriptions.Item label="状态">
              <Tag color={statusColors[detail.status]}>{statusLabels[detail.status] || detail.status}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="源工作区名称">{detail.workspace_name || '—'}</Descriptions.Item>
            <Descriptions.Item label="源工作区 ID">{detail.source_workspace_id}</Descriptions.Item>
            <Descriptions.Item label="模板名称">{detail.name || '—'}</Descriptions.Item>
            <Descriptions.Item label={t('common.description')}><Typography.Paragraph style={{ margin: 0 }}>{detail.description || '—'}</Typography.Paragraph></Descriptions.Item>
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
              <div style={snapshotContainerStyle}>
                <pre style={snapshotPreStyle}>
                  {JSON.stringify(detail.config_snapshot ?? {}, null, 2)}
                </pre>
              </div>
            </Descriptions.Item>
            <Descriptions.Item label="Skill 快照">
              <div style={snapshotContainerStyle}>
                <pre style={snapshotPreStyle}>
                  {JSON.stringify(detail.skill_snapshots ?? [], null, 2)}
                </pre>
              </div>
            </Descriptions.Item>
            <Descriptions.Item label="MCP 快照">
              <div style={snapshotContainerStyle}>
                <pre style={snapshotPreStyle}>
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
    </div>
  );
}
