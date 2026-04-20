import { useState, useEffect } from 'react';
import { useOutletContext } from 'react-router-dom';
import { Select, Spin, Typography, Tag, Space, message } from 'antd';
import { workspaceModelsApi } from '@/api/modules/user/workspaceModels';
import { invalidateWarmup } from '@/utils/warmupManager';
import type { ModelEntry } from '@/api/types';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';

export default function ModelsPage() {
  const { workspaceId: wid } = useOutletContext<WorkspaceContext>();
  const [models, setModels] = useState<ModelEntry[]>([]);
  const [activeModelId, setActiveModelId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [switching, setSwitching] = useState(false);

  useEffect(() => {
    workspaceModelsApi.available(wid)
      .then(setModels)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [wid]);

  const handleSwitch = async (modelId: number) => {
    setSwitching(true);
    try {
      await workspaceModelsApi.switchActive(wid, modelId);
      setActiveModelId(modelId);
      invalidateWarmup(wid);
      message.success('模型已切换');
    } catch { message.error('切换失败'); }
    setSwitching(false);
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <div style={{ padding: 24, maxWidth: 600 }}>
      <Typography.Title level={4} style={{ marginBottom: 16 }}>模型</Typography.Title>
      <Typography.Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
        选择此工作区使用的 LLM 模型
      </Typography.Text>
      <Select
        style={{ width: '100%' }}
        placeholder="选择模型"
        value={activeModelId}
        loading={switching}
        onChange={handleSwitch}
        options={models.map((m) => ({
          value: m.id,
          label: (
            <Space>
              {m.display_name}
              <Tag style={{ fontSize: 11 }}>{m.model_key}</Tag>
              {m.is_default && <Tag color="green" style={{ fontSize: 11 }}>默认</Tag>}
            </Space>
          ),
        }))}
      />
    </div>
  );
}
