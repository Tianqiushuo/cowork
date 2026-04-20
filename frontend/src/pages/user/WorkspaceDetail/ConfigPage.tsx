import { useOutletContext } from 'react-router-dom';
import { Form, InputNumber, Button, Card, message, Slider, Switch, Input } from 'antd';
import { useEffect, useState } from 'react';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';
import { workspaceConfigApi } from '@/api/modules/user/workspaceConfig';
import { invalidateWarmup } from '@/utils/warmupManager';
import { useIsMobile } from '@/hooks/useIsMobile';

/**
 * Inline SliderWithValue — replicates CoPaw console SliderWithValue component.
 * Shows a Slider on the left and the current value on the right.
 */
function SliderWithValue({
  value,
  min,
  max,
  step,
  marks,
  onChange,
  layout = 'horizontal',
}: {
  value?: number;
  min?: number;
  max?: number;
  step?: number;
  marks?: Record<number, string>;
  onChange?: (v: number) => void;
  layout?: 'horizontal' | 'vertical';
}) {
  const formatValue = (v: number) => (v >= 1 ? v.toString() : v.toFixed(2));
  const stacked = layout === 'vertical';
  return (
    <div
      style={{
        display: 'flex',
        flexDirection: stacked ? 'column' : 'row',
        alignItems: stacked ? 'stretch' : 'center',
        gap: stacked ? 8 : 16,
      }}
    >
      <div style={{ flex: 1, minWidth: 0 }}>
        <Slider value={value} min={min} max={max} step={step} marks={marks} onChange={onChange} />
      </div>
      <div
        style={{
          minWidth: stacked ? undefined : 50,
          textAlign: stacked ? 'left' : 'right',
          lineHeight: '32px',
          flexShrink: 0,
        }}
      >
        <span style={{ fontWeight: 500, color: '#1890ff' }}>
          {value !== undefined ? formatValue(value) : '-'}
        </span>
      </div>
    </div>
  );
}

export default function ConfigPage() {
  const { workspaceId: wid, workspace } = useOutletContext<WorkspaceContext>();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const isMobile = useIsMobile();
  const sliderLayout = isMobile ? 'vertical' : 'horizontal';

  const fetchConfig = async () => {
    setLoading(true);
    try {
      const config = await workspaceConfigApi.getConfig(wid);
      form.setFieldsValue(config);
    } catch {
      message.error('加载配置失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchConfig();
  }, [wid]);

  const handleSave = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      await workspaceConfigApi.updateConfig(wid, values);
      invalidateWarmup(wid);
      message.success('保存成功');
    } catch {
      message.error('保存失败');
    } finally {
      setSaving(false);
    }
  };

  const isReadOnly = workspace?.type === 'template_direct';

  // Watched values for auto-computed thresholds
  const maxInputLength = Form.useWatch('max_input_length', form) ?? 0;
  const memoryCompactRatio = Form.useWatch(['context_compact', 'memory_compact_ratio'], form);
  const memoryReserveRatio = Form.useWatch(['context_compact', 'memory_reserve_ratio'], form);

  const contextCompactThreshold = Math.floor((maxInputLength ?? 0) * (memoryCompactRatio ?? 0));
  const contextCompactReserveThreshold = Math.floor((maxInputLength ?? 0) * (memoryReserveRatio ?? 0));

  return (
    <div
      style={{
        padding: isMobile ? 12 : 24,
        maxWidth: 1200,
        width: '100%',
        margin: '0 auto',
        boxSizing: 'border-box',
        paddingBottom: isMobile
          ? 'calc(12px + env(safe-area-inset-bottom, 0px))'
          : undefined,
      }}
    >
      <h2 style={{ marginBottom: isMobile ? 16 : 24, fontSize: isMobile ? 18 : undefined }}>
        运行配置
      </h2>
      <Form form={form} layout="vertical" disabled={isReadOnly}>

        {/* ===== 基础配置 ===== */}
        <Card
          title="基础配置"
          style={{ marginBottom: 16 }}
          styles={{ body: { padding: isMobile ? 12 : undefined } }}
        >
          <Form.Item
            label="最大迭代次数"
            name="max_iters"
            tooltip="ReAct 智能体的最大推理-行动迭代次数"
            rules={[{ required: true, type: 'number', min: 1 }]}
          >
            <InputNumber min={1} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            label="最大输入长度"
            name="max_input_length"
            tooltip="模型上下文窗口的最大输入长度（token 数）"
            rules={[{ required: true, type: 'number', min: 1000 }]}
          >
            <InputNumber min={1000} step={1024} style={{ width: '100%' }} />
          </Form.Item>
        </Card>

        {/* ===== 上下文压缩配置 ===== */}
        <Card
          title="上下文压缩配置"
          style={{ marginBottom: 16 }}
          styles={{ body: { padding: isMobile ? 12 : undefined } }}
        >
          <Form.Item
            label="启用上下文压缩"
            name={['context_compact', 'context_compact_enabled']}
            valuePropName="checked"
            tooltip="自动压缩上下文，防止上下文窗口溢出"
          >
            <Switch />
          </Form.Item>

          <Form.Item
            label="上下文压缩比例"
            name={['context_compact', 'memory_compact_ratio']}
            tooltip="当上下文长度达到最大上下文长度的该比例时，触发自动压缩"
            rules={[{ required: true, message: '上下文压缩比例为必填项' }]}
          >
            <SliderWithValue
              layout={sliderLayout}
              min={0.3}
              max={0.9}
              step={0.01}
              marks={{ 0.3: '0.3', 0.6: '0.6', 0.9: '0.9' }}
            />
          </Form.Item>

          <Form.Item
            label="上下文压缩阈值（tokens）"
            tooltip="根据最大上下文长度与压缩比例自动计算，上下文超过此 token 数时触发压缩"
          >
            <Input
              disabled
              value={contextCompactThreshold > 0 ? contextCompactThreshold.toLocaleString() : ''}
              placeholder="自动计算"
            />
          </Form.Item>

          <Form.Item
            label="上下文保留比例"
            name={['context_compact', 'memory_reserve_ratio']}
            tooltip="为保持上下文连贯性，该比例的最新上下文会被保留，不会被压缩"
            rules={[{ required: true, message: '上下文保留比例为必填项' }]}
          >
            <SliderWithValue
              layout={sliderLayout}
              min={0.05}
              max={0.3}
              step={0.01}
              marks={{ 0.05: '0.05', 0.15: '0.15', 0.3: '0.3' }}
            />
          </Form.Item>

          <Form.Item
            label="上下文保留阈值（tokens）"
            tooltip="根据最大上下文长度与保留比例自动计算，压缩后至少保留此 token 数的最新上下文"
          >
            <Input
              disabled
              value={contextCompactReserveThreshold > 0 ? contextCompactReserveThreshold.toLocaleString() : ''}
              placeholder="自动计算"
            />
          </Form.Item>
        </Card>

        {/* ===== 工具结果压缩配置 ===== */}
        <Card
          title="工具结果压缩配置"
          style={{ marginBottom: 16 }}
          styles={{ body: { padding: isMobile ? 12 : undefined } }}
        >
          <Form.Item
            label="启用工具结果压缩"
            name={['tool_result_compact', 'enabled']}
            valuePropName="checked"
            tooltip="对过长的工具调用结果进行压缩，节省上下文空间"
          >
            <Switch />
          </Form.Item>

          <Form.Item
            label="最新工具结果范围（recent_n）"
            name={['tool_result_compact', 'recent_n']}
            tooltip="将消息列表分为两段：最近的 N 条消息与更早的消息，两段分别使用不同的压缩字节阈值"
            rules={[{ required: true, message: '最新工具结果范围为必填项' }]}
          >
            <SliderWithValue
              layout={sliderLayout}
              min={1}
              max={10}
              step={1}
              marks={{ 1: '1', 5: '5', 10: '10' }}
            />
          </Form.Item>

          <Form.Item
            label="超出 recent_n 的工具调用结果最大字节数"
            name={['tool_result_compact', 'old_max_bytes']}
            tooltip="早期消息（N 条以外）中工具结果超过此字节数时将被压缩，须小于最新消息阈值"
            rules={[{ required: true, message: '此项为必填项' }]}
          >
            <InputNumber style={{ width: '100%' }} min={100} step={100} placeholder="请输入字节阈值" />
          </Form.Item>

          <Form.Item
            label="recent_n 内的工具调用结果最大字节数"
            name={['tool_result_compact', 'recent_max_bytes']}
            dependencies={[['tool_result_compact', 'old_max_bytes']]}
            tooltip="最近 N 条消息中工具结果超过此字节数时将被压缩，须大于早期消息阈值"
            rules={[
              { required: true, message: '此项为必填项' },
              {
                validator: async (_: unknown, value: number) => {
                  const oldMaxBytes = form.getFieldValue(['tool_result_compact', 'old_max_bytes']);
                  if (
                    typeof value !== 'number' ||
                    typeof oldMaxBytes !== 'number' ||
                    value > oldMaxBytes
                  ) {
                    return;
                  }
                  throw new Error('最新消息阈值必须大于早期消息阈值');
                },
              },
            ]}
          >
            <InputNumber style={{ width: '100%' }} min={1000} step={1000} placeholder="请输入字节阈值" />
          </Form.Item>

          <Form.Item
            label="工具调用的文件保留天数"
            name={['tool_result_compact', 'retention_days']}
            tooltip="压缩后的工具结果文件保留天数，过期自动清理"
            rules={[{ required: true, message: '工具调用的文件保留天数为必填项' }]}
          >
            <SliderWithValue
              layout={sliderLayout}
              min={1}
              max={10}
              step={1}
              marks={{ 1: '1', 5: '5', 10: '10' }}
            />
          </Form.Item>
        </Card>

        {/* ===== 记忆摘要配置 ===== */}
        <Card
          title="记忆摘要配置"
          style={{ marginBottom: 16 }}
          styles={{ body: { padding: isMobile ? 12 : undefined } }}
        >
          <Form.Item
            label="启用记忆摘要"
            name={['memory_summary', 'memory_summary_enabled']}
            valuePropName="checked"
            tooltip="启用后，Agent会自动检索长期记忆"
          >
            <Switch />
          </Form.Item>

          <Form.Item
            label="强制记忆搜索"
            name={['memory_summary', 'force_memory_search']}
            valuePropName="checked"
            tooltip="强制在每次对话时搜索记忆"
          >
            <Switch />
          </Form.Item>

          <Form.Item
            label="强制搜索最大结果数"
            name={['memory_summary', 'force_max_results']}
            tooltip="强制搜索时返回的最大记忆条目数"
            rules={[
              { required: true, message: '强制搜索最大结果数为必填项' },
              { type: 'number', min: 1, message: '最小值为 1' },
            ]}
          >
            <InputNumber style={{ width: '100%' }} min={1} step={1} placeholder="请输入最大结果数" />
          </Form.Item>

          <Form.Item
            label="强制搜索最小相似度分数"
            name={['memory_summary', 'force_min_score']}
            tooltip="记忆搜索结果的最小相似度阈值（0-1）"
            rules={[{ required: true, message: '强制搜索最小相似度分数为必填项' }]}
          >
            <SliderWithValue
              layout={sliderLayout}
              min={0}
              max={1}
              step={0.05}
              marks={{ 0: '0', 0.5: '0.5', 1: '1' }}
            />
          </Form.Item>

          <Form.Item
            label="启动时重建记忆索引"
            name={['memory_summary', 'rebuild_memory_index_on_start']}
            valuePropName="checked"
            tooltip="Agent启动时是否重建记忆向量索引"
          >
            <Switch />
          </Form.Item>
        </Card>

        <div
          style={
            isMobile
              ? {
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 8,
                }
              : { textAlign: 'right' }
          }
        >
          <Button block={isMobile} onClick={fetchConfig} style={{ marginRight: isMobile ? 0 : 8 }}>
            重置
          </Button>
          <Button
            block={isMobile}
            type="primary"
            onClick={handleSave}
            loading={saving}
            disabled={isReadOnly}
          >
            保存
          </Button>
        </div>
      </Form>
    </div>
  );
}
