import { useState, useEffect } from 'react';
import { Card, Tree, Empty, Spin } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminHrmSysDeptApi } from '@/api/modules/admin/hrmSysDept';
import type { HrmSysDeptOrgNode } from '@/api/modules/admin/hrmSysDept';

function toTreeNodes(
  nodes: HrmSysDeptOrgNode[],
): { title: string; key: string; children?: ReturnType<typeof toTreeNodes> }[] {
  return nodes.map((d) => ({
    title: d.name ?? d.dept_id,
    key: d.dept_id,
    children: d.children?.length ? toTreeNodes(d.children) : undefined,
  }));
}

export default function DepartmentsPage() {
  const { t } = useTranslation();
  const [tree, setTree] = useState<HrmSysDeptOrgNode[]>([]);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      setTree(await adminHrmSysDeptApi.getOrgTree());
    } catch {
      setTree([]);
    }
    setLoading(false);
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <Card title={t('admin.departments')}>
      {tree.length === 0 ? (
        <Empty />
      ) : (
        <Tree treeData={toTreeNodes(tree)} showLine expandAction="click" />
      )}
    </Card>
  );
}
