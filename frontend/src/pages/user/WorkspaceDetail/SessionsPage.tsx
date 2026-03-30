import { useState, useEffect, useCallback } from 'react';
import { useOutletContext } from 'react-router-dom';
import { List, Button, Tag, Space, Empty, Spin, Typography, Popconfirm, message, Divider, Tooltip } from 'antd';
import { workspacesApi } from '@/api/modules/user/workspaces';
import { chatApi } from '@/api/modules/user/chat';
import type { Session } from '@/api/types';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';

export default function SessionsPage() {
  const { workspaceId: wid } = useOutletContext<WorkspaceContext>();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try { setSessions(await workspacesApi.listSessions(wid)); } catch { /* */ }
    setLoading(false);
  }, [wid]);

  useEffect(() => { load(); }, [load]);

  // 渠道标签映射
  const channelLabels: Record<string, { text: string; color: string }> = {
    feishu: { text: '飞书', color: 'blue' },
    wecom: { text: '企微', color: 'green' },
    dingtalk: { text: '钉钉', color: 'cyan' },
    web: { text: 'Web', color: 'default' },
  };

  // 会话分组
  const activeIMSessions = sessions.filter(s => s.is_channel_fixed && s.channel_enabled);
  const disabledIMSessions = sessions.filter(s => s.is_channel_fixed && !s.channel_enabled);
  const consoleSessions = sessions.filter(s => !s.is_channel_fixed);

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  // 渲染单个会话
  const renderSession = (s: Session) => {
    const canDelete = !s.is_channel_fixed || !s.channel_enabled;
    const isDisabled = s.is_channel_fixed && !s.channel_enabled;
    const channelInfo = channelLabels[s.session_source_type] || { text: s.session_source_type, color: 'default' };

    return (
      <List.Item
        key={s.id}
        actions={canDelete ? [
          <Popconfirm
            key="delete"
            title="确定删除此会话？"
            onConfirm={async () => {
              try {
                await chatApi.deleteSession(s.id);
                message.success('已删除');
                load();
              } catch {
                message.error('删除失败');
              }
            }}
          >
            <Button danger size="small">删除</Button>
          </Popconfirm>
        ] : []}
      >
        <List.Item.Meta
          title={
            <Space>
              {s.title || `会话 #${s.id}`}
              <Tooltip title={`${channelInfo.text} 渠道`}>
                <Tag color={channelInfo.color}>{channelInfo.text}</Tag>
              </Tooltip>
              {s.is_channel_fixed && s.channel_enabled && <Tag color="orange">只读</Tag>}
              {isDisabled && <Tag color="red">已禁用</Tag>}
            </Space>
          }
          description={`创建于 ${new Date(s.created_at).toLocaleString()}`}
        />
      </List.Item>
    );
  };

  return (
    <div style={{ padding: 24 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <Typography.Title level={4} style={{ margin: 0 }}>会话</Typography.Title>
        <Button type="primary" onClick={async () => {
          try { await workspacesApi.createSession(wid); message.success('会话已创建'); load(); }
          catch { message.error('创建失败'); }
        }}>新建会话</Button>
      </div>

      {sessions.length === 0 ? <Empty description="暂无会话" /> : (
        <>
          {activeIMSessions.length > 0 && (
            <>
              <Divider orientation="left">IM 固定会话</Divider>
              <List dataSource={activeIMSessions} renderItem={renderSession} />
            </>
          )}

          {disabledIMSessions.length > 0 && (
            <>
              <Divider orientation="left">已禁用的 IM 会话</Divider>
              <List dataSource={disabledIMSessions} renderItem={renderSession} />
            </>
          )}

          {consoleSessions.length > 0 && (
            <>
              <Divider orientation="left">Web 会话</Divider>
              <List dataSource={consoleSessions} renderItem={renderSession} />
            </>
          )}
        </>
      )}
    </div>
  );
}
