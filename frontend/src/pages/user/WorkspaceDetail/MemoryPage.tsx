import { useState, useEffect } from 'react';
import { useOutletContext } from 'react-router-dom';
import { Button, Spin, Typography, message } from 'antd';
import { workspaceMemoryApi } from '@/api/modules/user/workspaceMemory';
import MarkdownEditor from '@/components/MarkdownEditor';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';

export default function MemoryPage() {
  const { workspaceId: wid } = useOutletContext<WorkspaceContext>();
  const [content, setContent] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    workspaceMemoryApi.read(wid, 'MEMORY.md')
      .then((r) => setContent(r.content || ''))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [wid]);

  const handleSave = async () => {
    setSaving(true);
    try { await workspaceMemoryApi.write(wid, 'MEMORY.md', content); message.success('保存成功'); }
    catch { message.error('保存失败'); }
    setSaving(false);
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <div style={{ padding: 24 }}>
      <Typography.Title level={4} style={{ marginBottom: 16 }}>记忆</Typography.Title>
      <Typography.Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
        Agent 的长期记忆，支持 Markdown 格式
      </Typography.Text>
      <MarkdownEditor value={content} onChange={setContent} rows={20} />
      <Button type="primary" loading={saving} onClick={handleSave} style={{ marginTop: 16 }}>保存</Button>
    </div>
  );
}
