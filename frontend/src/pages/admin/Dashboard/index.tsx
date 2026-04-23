import { useState, useEffect } from 'react';
import { Card, Row, Col, Statistic, Spin, Tag, List, Table, Typography, Empty } from 'antd';
import {
  UserOutlined,
  AppstoreOutlined,
  DesktopOutlined,
  MessageOutlined,
  CloudServerOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
} from '@ant-design/icons';
import { adminDashboardApi, type DashboardOverview } from '@/api/modules/admin/dashboard';

const statusColor: Record<string, string> = {
  healthy: 'green',
  unhealthy: 'red',
  draining: 'orange',
  stopped: 'default',
};

function portFromUrl(url: string): string {
  return url.split(':').pop() ?? url;
}

export default function DashboardPage() {
  const [data, setData] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    adminDashboardApi.overview()
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  const channelLabels: Record<string, string> = {
    web: 'Web',
    wecom: '企微',
    feishu: '飞书',
    dingtalk: '钉钉',
    telegram: 'Telegram',
    discord: 'Discord',
    api: 'API',
    system: '系统',
  };

  // Worker 表格
  interface WorkerRow {
    key: string;
    url: string;
    port: string;
    status: string;
    agent_count: number;
    max_agents: number;
    agents: { url: string; status: string; agent_count: number; max_agents: number; index: number; last_health_check: number; consecutive_failures: number };
  }

  const workerColumns: import('antd').TableProps<WorkerRow>['columns'] = [
    { title: '端口', dataIndex: 'port', width: 80 },
    { title: '状态', dataIndex: 'status', width: 100, render: (s: string) => (
      <Tag color={statusColor[s] || 'default'}>{s}</Tag>
    )},
    { title: 'Agent 数', dataIndex: 'agent_count', width: 100 },
    { title: '容量', dataIndex: 'max_agents', width: 80 },
    { title: 'Agent 列表', dataIndex: 'agents', render: (_: unknown, r: WorkerRow) => {
      const agents = data?.worker_agent_details?.[r.url] ?? [];
      if (agents.length === 0) return <Typography.Text type="secondary">无</Typography.Text>;
      const display = agents.slice(0, 20);
      const rest = agents.length - display.length;
      return (
        <>
          {display.map(a => (
            <Tag key={a.id} color="blue" style={{ marginBottom: 4, fontSize: 11 }}>{a.name || a.id}</Tag>
          ))}
          {rest > 0 && <Tag color="default" style={{ marginBottom: 4 }}>+{rest} more</Tag>}
        </>
      );
    }},
  ];

  const workerDataSource: WorkerRow[] = (data?.workers ?? []).map(w => ({
    ...w,
    port: portFromUrl(w.url),
    agents: w,
    key: w.url,
  }));

  return (
    <div>
      <Typography.Title level={4} style={{ marginBottom: 24 }}>仪表盘</Typography.Title>

      {/* 系统概览 */}
      <Card title="系统概览" style={{ marginBottom: 16 }}>
        <Row gutter={[16, 16]}>
          <Col xs={24} sm={12} lg={4}>
            <Statistic title="用户总数" value={data?.total_users ?? 0} prefix={<UserOutlined />} />
          </Col>
          <Col xs={24} sm={12} lg={4}>
            <Statistic title="在线用户" value={data?.online_users ?? 0} prefix={<UserOutlined />} valueStyle={{ color: '#52c41a' }} />
          </Col>
          <Col xs={24} sm={12} lg={4}>
            <Statistic title="已发布模板" value={data?.total_templates ?? 0} prefix={<AppstoreOutlined />} />
          </Col>
          <Col xs={24} sm={12} lg={4}>
            <Statistic title="活跃工作区" value={data?.total_workspaces ?? 0} prefix={<DesktopOutlined />} />
          </Col>
          <Col xs={24} sm={12} lg={4}>
            <Statistic title="对话总数" value={data?.total_sessions ?? 0} prefix={<MessageOutlined />} />
          </Col>
        </Row>
      </Card>

      {/* 在线用户 */}
      <Card title={`在线用户`} extra={<Tag>{data?.online_users ?? 0}</Tag>} style={{ marginBottom: 16 }}>
        {(data?.online_user_list && data.online_user_list.length > 0)
          ? (
            <List
              size="small"
              dataSource={data.online_user_list}
              renderItem={u => (
                <List.Item>
                  <Tag color="green">{u.user_code ?? '-'}</Tag> {u.name}
                </List.Item>
              )}
            />
          )
          : <Empty description="暂无在线用户" image={Empty.PRESENTED_IMAGE_SIMPLE} />
        }
      </Card>

      {/* 活跃用户 */}
      <Card title={`活跃用户（24h 内登录）`} extra={<Tag>{data?.recent_user_count ?? 0}</Tag>} style={{ marginBottom: 16 }}>
        {(data?.recent_users && data.recent_users.length > 0)
          ? (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
              {data.recent_users.map(u => (
                <div key={u.user_code} style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <Tag color="cyan" style={{ margin: 0 }}>{u.user_code ?? '-'}</Tag>
                  <span>{u.name}</span>
                </div>
              ))}
            </div>
          )
          : <Empty description="暂无活跃用户" image={Empty.PRESENTED_IMAGE_SIMPLE} />
        }
      </Card>

      {/* CoPaw Worker 池 */}
      <Card title="CoPaw Worker 池" style={{ marginBottom: 16 }}>
        <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
          <Col span={8}>
            <Statistic
              title="池大小"
              value={data?.pool_size ?? 0}
              prefix={<CloudServerOutlined />}
            />
          </Col>
          <Col span={8}>
            <Statistic
              title="健康 Worker"
              value={(data?.workers ?? []).filter(w => w.status === 'healthy').length}
              prefix={<CheckCircleOutlined />}
              valueStyle={{ color: '#52c41a' }}
            />
          </Col>
          <Col span={8}>
            <Statistic
              title="总 Agent 数"
              value={(data?.workers ?? []).reduce((s, w) => s + w.agent_count, 0)}
            />
          </Col>
        </Row>
        <Table
          columns={workerColumns}
          dataSource={workerDataSource}
          size="small"
          pagination={false}
        />
      </Card>

      {/* 会话渠道分布 */}
      {data?.session_by_channel && Object.keys(data.session_by_channel).length > 0 && (
        <Card title="会话渠道分布" style={{ marginBottom: 16 }}>
          <Row gutter={[16, 16]}>
            {Object.entries(data.session_by_channel).map(([channel, count]) => (
              <Col xs={24} sm={12} lg={6} key={channel}>
                <Statistic
                  title={channelLabels[channel] || channel}
                  value={count}
                  prefix={<MessageOutlined />}
                />
              </Col>
            ))}
          </Row>
        </Card>
      )}

      {/* 用户工作区分布 */}
      {data?.user_workspace_list && data.user_workspace_list.length > 0 && (
        <Card title="用户工作区分布">
          <List
            size="small"
            dataSource={data.user_workspace_list}
            renderItem={item => (
              <List.Item>
                <Tag color="purple">{item.user_code ?? '-'}</Tag>
                {item.name}
                <span style={{ marginLeft: 8, color: '#888' }}>
                  — {item.count} 个工作区 / {item.session_count} 个会话
                </span>
              </List.Item>
            )}
          />
        </Card>
      )}
    </div>
  );
}
