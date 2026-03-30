import { Drawer, Typography, List, Tag, Space } from 'antd';

interface SkillDetailDrawerProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string | null;
  version?: number;
  changelog?: Array<{ version: number; changelog: string; published_at: string }>;
  extra?: React.ReactNode;
}

export default function SkillDetailDrawer({
  open,
  onClose,
  title,
  description,
  version,
  changelog,
  extra,
}: SkillDetailDrawerProps) {
  return (
    <Drawer
      title={title}
      open={open}
      onClose={onClose}
      width={520}
      extra={extra}
    >
      <Space direction="vertical" size="large" style={{ width: '100%' }}>
        {version !== undefined && (
          <div>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>当前版本</Typography.Text>
            <div><Tag>v{version}</Tag></div>
          </div>
        )}

        <div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>描述</Typography.Text>
          <Typography.Paragraph style={{ marginTop: 8 }}>
            {description || '暂无描述'}
          </Typography.Paragraph>
        </div>

        {changelog && changelog.length > 0 && (
          <div>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>版本历史</Typography.Text>
            <List
              style={{ marginTop: 8 }}
              dataSource={changelog}
              renderItem={(item) => (
                <List.Item key={item.version}>
                  <List.Item.Meta
                    title={<Space><Tag>v{item.version}</Tag><span>{item.changelog}</span></Space>}
                    description={new Date(item.published_at).toLocaleString()}
                  />
                </List.Item>
              )}
            />
          </div>
        )}
      </Space>
    </Drawer>
  );
}
