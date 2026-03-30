import { useState, useEffect } from 'react';
import { Card, Tabs, Table, Tag, message } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminPermissionsApi } from '@/api/modules/admin/permissions';
import PermissionGrantEditor from '@/components/PermissionGrantEditor';
import type { Permission } from '@/api/types';
import type { ColumnsType } from 'antd/es/table';

const assetTypes = ['template', 'skill', 'mcp', 'model_entry'];

export default function PermissionsPage() {
  const { t } = useTranslation();
  const [activeType, setActiveType] = useState('template');
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [loading, setLoading] = useState(false);

  const load = async (type = activeType) => {
    setLoading(true);
    try { setPermissions(await adminPermissionsApi.query(type)); } catch { /* ignore */ }
    setLoading(false);
  };

  useEffect(() => { load(); }, [activeType]);

  const handleGrant = async (granteeType: string, granteeId: string) => {
    await adminPermissionsApi.grant({ asset_type: activeType, asset_id: 0, grantee_type: granteeType, grantee_id: granteeId });
    load();
  };

  const handleRevoke = async (id: number) => {
    await adminPermissionsApi.revoke(id);
    message.success(t('common.success'));
    load();
  };

  const columns: ColumnsType<Permission> = [
    { title: '资产类型', dataIndex: 'asset_type', key: 'asset_type', render: (v: string) => <Tag>{v}</Tag> },
    { title: '资产 ID', dataIndex: 'asset_id', key: 'asset_id' },
    { title: '授权对象', key: 'grantee', render: (_: unknown, r: Permission) => <Tag color="blue">{r.grantee_type === 'all' ? '全部' : `${r.grantee_type}: ${r.grantee_id}`}</Tag> },
    { title: '授权时间', dataIndex: 'created_at', key: 'created_at', render: (d: string) => new Date(d).toLocaleDateString() },
  ];

  return (
    <Card title={t('admin.permissions')}>
      <Tabs activeKey={activeType} onChange={setActiveType}
        items={assetTypes.map((t) => ({ key: t, label: t }))}
      />
      <div style={{ marginBottom: 16 }}>
        <PermissionGrantEditor permissions={permissions} onGrant={handleGrant} onRevoke={handleRevoke} />
      </div>
      <Table rowKey="id" columns={columns} dataSource={permissions} loading={loading} pagination={false} />
    </Card>
  );
}
