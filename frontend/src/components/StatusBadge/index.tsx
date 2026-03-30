import { Tag } from 'antd';

const defaultColors: Record<string, string> = {
  active: 'success',
  published: 'success',
  draft: 'default',
  offline: 'warning',
  deleted: 'error',
  disabled: 'error',
  synced: 'success',
  syncing: 'processing',
  sync_failed: 'error',
};

interface StatusBadgeProps {
  status: string;
  colors?: Record<string, string>;
}

export default function StatusBadge({ status, colors }: StatusBadgeProps) {
  const colorMap = { ...defaultColors, ...colors };
  return <Tag color={colorMap[status] || 'default'}>{status}</Tag>;
}
