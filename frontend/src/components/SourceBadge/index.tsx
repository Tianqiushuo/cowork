import { Tag } from 'antd';

const sourceMap: Record<string, { label: string; color: string }> = {
  web: { label: 'Web', color: 'blue' },
  wecom: { label: '企微', color: 'green' },
  feishu: { label: '飞书', color: 'purple' },
  dingtalk: { label: '钉钉', color: 'orange' },
  api: { label: 'API', color: 'cyan' },
  system: { label: '系统', color: 'default' },
};

interface SourceBadgeProps {
  source: string;
}

export default function SourceBadge({ source }: SourceBadgeProps) {
  const info = sourceMap[source] || { label: source, color: 'default' };
  return <Tag color={info.color}>{info.label}</Tag>;
}
