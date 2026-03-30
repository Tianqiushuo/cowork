import { Card, Tag, Switch, Button, Space, Typography, Popconfirm } from 'antd';
import { DeleteOutlined, UploadOutlined } from '@ant-design/icons';

interface AssetCardProps {
  name: string;
  description?: string | null;
  type?: 'skill' | 'mcp';
  status?: string;
  version?: number;
  hasUpdate?: boolean;
  enabled?: boolean;
  onToggle?: (enabled: boolean) => void;
  onDelete?: () => void;
  onUpgrade?: () => void;
  onClick?: () => void;
}

export default function AssetCard({ name, description, type = 'skill', status, version, hasUpdate, enabled, onToggle, onDelete, onUpgrade, onClick }: AssetCardProps) {
  return (
    <Card hoverable size="small" onClick={onClick}
      style={{ height: '100%' }}
      actions={[
        onToggle && <Switch key="toggle" size="small" checked={enabled} onChange={onToggle} onClick={(_, e) => e.stopPropagation()} />,
        onUpgrade && hasUpdate && <Button key="upgrade" type="link" size="small" icon={<UploadOutlined />} onClick={(e) => { e.stopPropagation(); onUpgrade(); }}>升级</Button>,
        onDelete && <Popconfirm key="del" title="确定删除？" onConfirm={onDelete}><Button type="link" size="small" danger icon={<DeleteOutlined />} onClick={(e) => e.stopPropagation()} /></Popconfirm>,
      ].filter(Boolean) as React.ReactNode[]}
    >
      <Card.Meta
        title={<Space>{name}{version && <Tag>v{version}</Tag>}{hasUpdate && <Tag color="blue">可升级</Tag>}</Space>}
        description={
          <>
            <Typography.Paragraph ellipsis={{ rows: 2 }} style={{ marginBottom: 4, fontSize: 12 }}>
              {description || '暂无描述'}
            </Typography.Paragraph>
            <Space size={4}>
              <Tag color={type === 'skill' ? 'purple' : 'cyan'}>{type === 'skill' ? 'Skill' : 'MCP'}</Tag>
              {status && <Tag color={status === 'active' ? 'green' : 'default'}>{status}</Tag>}
            </Space>
          </>
        }
      />
    </Card>
  );
}
