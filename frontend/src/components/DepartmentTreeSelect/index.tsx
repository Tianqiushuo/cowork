import { useState, useEffect } from 'react';
import { TreeSelect } from 'antd';
import { adminDepartmentsApi } from '@/api/modules/admin/departments';
import type { Department } from '@/api/types';

interface DepartmentTreeSelectProps {
  value?: number[];
  onChange?: (value: number[]) => void;
  multiple?: boolean;
  placeholder?: string;
}

function toTreeData(depts: Department[]): { title: string; value: number; children?: ReturnType<typeof toTreeData> }[] {
  return depts.map((d) => ({
    title: d.name,
    value: d.id,
    children: d.children?.length ? toTreeData(d.children) : undefined,
  }));
}

export default function DepartmentTreeSelect({ value, onChange, multiple = true, placeholder = '选择部门' }: DepartmentTreeSelectProps) {
  const [treeData, setTreeData] = useState<ReturnType<typeof toTreeData>>([]);

  useEffect(() => {
    adminDepartmentsApi.getTree().then((tree) => setTreeData(toTreeData(tree))).catch(() => {});
  }, []);

  return (
    <TreeSelect
      value={value}
      onChange={onChange}
      treeData={treeData}
      multiple={multiple}
      placeholder={placeholder}
      treeDefaultExpandAll
      allowClear
      style={{ width: '100%' }}
    />
  );
}
