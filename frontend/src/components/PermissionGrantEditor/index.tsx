import { useState } from 'react';
import { Select, Space, Button, Tag, message } from 'antd';
import { PlusOutlined, DeleteOutlined } from '@ant-design/icons';
import type { Permission } from '@/api/types';

interface PermissionGrantEditorProps {
  permissions: Permission[];
  onGrant: (granteeType: string, granteeId: string) => Promise<void>;
  onRevoke: (permId: number) => Promise<void>;
}

export default function PermissionGrantEditor({ permissions, onGrant, onRevoke }: PermissionGrantEditorProps) {
  const [granteeType, setGranteeType] = useState('all');
  const [granteeId, setGranteeId] = useState('__ALL__');
  const [loading, setLoading] = useState(false);

  const handleGrant = async () => {
    setLoading(true);
    try {
      await onGrant(granteeType, granteeId);
      message.success('授权成功');
    } catch {
      message.error('授权失败');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Select value={granteeType} onChange={(v) => { setGranteeType(v); setGranteeId(v === 'all' ? '__ALL__' : ''); }} style={{ width: 120 }}
          options={[{ value: 'all', label: '全部' }, { value: 'department', label: '部门' }, { value: 'user', label: '用户' }]}
        />
        {granteeType !== 'all' && (
          <Select value={granteeId} onChange={setGranteeId} style={{ width: 200 }} placeholder={granteeType === 'department' ? '输入部门ID' : '输入用户ID'}
            mode="tags" maxCount={1}
          />
        )}
        <Button type="primary" icon={<PlusOutlined />} loading={loading} onClick={handleGrant}>授权</Button>
      </Space>
      <div>
        {permissions.map((p) => (
          <Tag key={p.id} closable onClose={() => onRevoke(p.id)} style={{ marginBottom: 8 }}>
            {p.grantee_type === 'all' ? '全部用户' : `${p.grantee_type}: ${p.grantee_id}`}
          </Tag>
        ))}
      </div>
    </div>
  );
}
