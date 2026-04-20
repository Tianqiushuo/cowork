import { useState, useEffect, useCallback } from 'react';
import { useOutletContext } from 'react-router-dom';
import { Row, Col, Card, Button, Empty, Spin, message, Tag, Space, Typography, Popconfirm, Tabs } from 'antd';
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { workspaceMcpsApi } from '@/api/modules/user/workspaceMcps';
import { invalidateWarmup } from '@/utils/warmupManager';
import type { McpBinding } from '@/api/types';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';
import styles from './McpsPage.module.less';

export default function McpsPage() {
  const { workspaceId: wid } = useOutletContext<WorkspaceContext>();
  const [mcps, setMcps] = useState<McpBinding[]>([]);
  const [available, setAvailable] = useState<Array<{id: number; name: string; description?: string}>>([]);
  const [loading, setLoading] = useState(true);
  const [installing, setInstalling] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [installed, avail] = await Promise.all([
        workspaceMcpsApi.installed(wid),
        workspaceMcpsApi.available(wid)
      ]);
      setMcps(installed);
      setAvailable(avail);
    } catch { /* */ }
    setLoading(false);
  }, [wid]);

  useEffect(() => { load(); }, [load]);

  const handleUninstall = async (bindingId: number) => {
    try { await workspaceMcpsApi.uninstall(wid, bindingId); message.success('已卸载'); invalidateWarmup(wid); load(); }
    catch { message.error('卸载失败'); }
  };

  const handleInstall = async (mcpId: number) => {
    setInstalling(mcpId);
    try { await workspaceMcpsApi.install(wid, mcpId); message.success('已安装'); invalidateWarmup(wid); load(); }
    catch { message.error('安装失败'); }
    finally { setInstalling(null); }
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <div style={{ padding: 24 }}>
      <Typography.Title level={4} style={{ marginBottom: 24 }}>MCP</Typography.Title>

      <Tabs defaultActiveKey="installed" items={[
        {
          key: 'installed',
          label: '已安装',
          children: mcps.length === 0 ? <Empty description="暂未安装 MCP" /> : (
            <Row gutter={[16, 16]}>
              {mcps.map((m) => (
                <Col xs={24} sm={12} lg={8} key={m.id}>
                  <Card size="small" style={{ borderRadius: 12 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <Space>
                        <Typography.Text strong>{m.mcp_name || `MCP #${m.mcp_id}`}</Typography.Text>
                        <Tag color={m.relation_type === 'template_bundled' ? 'blue' : 'green'} style={{ fontSize: 11 }}>
                          {m.relation_type === 'template_bundled' ? '模板内置' : '手动安装'}
                        </Tag>
                      </Space>
                      <Popconfirm title="确定卸载？" onConfirm={() => handleUninstall(m.id)}>
                        <Button size="small" type="link" danger icon={<DeleteOutlined />} />
                      </Popconfirm>
                    </div>
                  </Card>
                </Col>
              ))}
            </Row>
          )
        },
        {
          key: 'available',
          label: '可安装',
          children: available.length === 0 ? <Empty description="暂无可安装的全局 MCP" /> : (
            <Row gutter={[16, 16]}>
              {available.map((m) => (
                <Col xs={24} sm={12} lg={8} key={m.id} className={styles.cardCol}>
                  <Card size="small" className={styles.mcpCard} style={{ borderRadius: 12 }}>
                    <div className={styles.cardInner}>
                      <Typography.Text strong className={styles.mcpTitle} ellipsis={{ tooltip: m.name }}>
                        {m.name}
                      </Typography.Text>
                      <div className={styles.mcpDesc} title={m.description || undefined}>
                        {m.description || '\u00a0'}
                      </div>
                      <Button
                        size="small"
                        type="primary"
                        icon={<PlusOutlined />}
                        className={styles.cardActionBtn}
                        loading={installing === m.id}
                        onClick={() => handleInstall(m.id)}
                      >
                        安装
                      </Button>
                    </div>
                  </Card>
                </Col>
              ))}
            </Row>
          )
        }
      ]} />
    </div>
  );
}
