import { useCallback, useEffect, useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Select,
  Spin,
  message,
  Grid,
} from 'antd';
import { useTranslation } from 'react-i18next';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';
import { workspacesApi, type CreateWorkspaceRequest } from '@/api/modules/user/workspaces';
import type { Workspace } from '@/api/types';
import { sysDictApi, type SysDictItem } from '@/api/modules/user/sysDict';
import ImageUpload from '@/components/ImageUpload';
import shareFormStyles from '@/components/ShareWorkspaceModal/index.module.css';

const APP_LAYER_DICT_TYPE = 'AI智能体应用分层';
const APP_TAG_DICT_TYPE = 'AI智能体应用标签';

const DEFAULT_USER_AGENT_APP_ICON_URL =
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-29-55_20260503233155.png';

function normalizeExampleQuestions(raw: unknown): { title?: string; content?: string }[] {
  if (!Array.isArray(raw)) return [];
  return raw.map((item) => {
    if (item && typeof item === 'object') {
      const o = item as Record<string, unknown>;
      return {
        title: typeof o.title === 'string' ? o.title : '',
        content: typeof o.content === 'string' ? o.content : '',
      };
    }
    return { title: '', content: '' };
  });
}

export default function WorkspaceBasicInfoPage() {
  const { t } = useTranslation();
  const { workspaceId } = useOutletContext<WorkspaceContext>();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [detail, setDetail] = useState<Workspace | null>(null);
  const [categoryOptions, setCategoryOptions] = useState<SysDictItem[]>([]);
  const [categoryLoading, setCategoryLoading] = useState(false);
  const [tagOptions, setTagOptions] = useState<SysDictItem[]>([]);
  const [tagLoading, setTagLoading] = useState(false);

  const screens = Grid.useBreakpoint();
  const isMobile = screens.md === false;

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setDetail(null);
    try {
      const ws = await workspacesApi.getWorkspace(workspaceId);
      setDetail(ws);
      const ic = ws.instance_config || {};
      form.setFieldsValue({
        name: ws.name || '',
        description: ws.description || '',
        display_category: (ic.display_category as string) || undefined,
        display_tags: Array.isArray(ic.display_tags) ? ic.display_tags : [],
        display_icon_url: (ic.display_icon_url as string) || DEFAULT_USER_AGENT_APP_ICON_URL,
        display_order: ic.display_order as number | undefined,
        welcome_content: (ic.welcome_content as string) || '',
        example_questions:
          normalizeExampleQuestions(ic.example_questions).length > 0
            ? normalizeExampleQuestions(ic.example_questions)
            : [{ title: '', content: '' }],
      });
    } catch {
      message.error('加载失败');
    } finally {
      setLoading(false);
    }
  }, [workspaceId, form]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  useEffect(() => {
    let cancelled = false;
    setCategoryLoading(true);
    setTagLoading(true);
    sysDictApi
      .listByTypeName(APP_LAYER_DICT_TYPE)
      .then((rows) => {
        if (!cancelled) setCategoryOptions(rows);
      })
      .catch(() => {
        if (!cancelled) {
          setCategoryOptions([]);
          message.error('应用分类字典加载失败');
        }
      })
      .finally(() => {
        if (!cancelled) setCategoryLoading(false);
      });
    sysDictApi
      .listByTypeName(APP_TAG_DICT_TYPE)
      .then((rows) => {
        if (!cancelled) setTagOptions(rows);
      })
      .catch(() => {
        if (!cancelled) {
          setTagOptions([]);
          message.error('应用标签字典加载失败');
        }
      })
      .finally(() => {
        if (!cancelled) setTagLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const createFormLayout = isMobile
    ? {}
    : ({
        labelCol: { flex: '0 0 6em' },
        wrapperCol: { flex: 1 },
      } as const);

  const handleSave = async () => {
    if (detail?.type !== 'personal_instance') return;
    try {
      const values = await form.validateFields();
      setSaving(true);
      const exampleQuestions = (values.example_questions || []).filter(
        (row: { title?: string; content?: string }) =>
          String(row?.title || '').trim() || String(row?.content || '').trim(),
      );
      const payload: CreateWorkspaceRequest = {
        name: values.name,
        description: values.description,
        display_category: values.display_category,
        display_tags: values.display_tags,
        display_icon_url: values.display_icon_url,
        display_order: values.display_order,
        welcome_content: values.welcome_content,
        example_questions: exampleQuestions,
      };
      await workspacesApi.updateWorkspace(workspaceId, payload);
      message.success('保存成功');
      await loadDetail();
    } catch (err: unknown) {
      const e = err as { errorFields?: unknown; message?: string };
      if (e?.errorFields) return;
      message.error(e?.message || '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const isPersonal = detail?.type === 'personal_instance';

  if (loading && !detail) {
    return (
      <div style={{ padding: isMobile ? 16 : 24, textAlign: 'center' }}>
        <Spin />
      </div>
    );
  }

  if (!detail) {
    return (
      <div style={{ padding: isMobile ? 16 : 24 }}>
        <Alert type="error" message="无法加载工作区" showIcon />
      </div>
    );
  }

  return (
    <div style={{ padding: isMobile ? 16 : 24, maxWidth: 880 }}>
      <Card title={t('workspace.sidebar_basic_info')} styles={{ body: { padding: isMobile ? 12 : 24 } }}>
        {detail?.type === 'template_direct' ? (
          <Alert
            type="info"
            showIcon
            message="当前为模板直用工作区，展示信息由广场模板提供，无法在此修改。"
          />
        ) : (
        <Form
          className={isMobile ? undefined : shareFormStyles.formDesktop}
          form={form}
          layout={isMobile ? 'vertical' : 'horizontal'}
          labelAlign={isMobile ? 'left' : 'right'}
          colon={false}
          labelWrap
          {...createFormLayout}
        >
          <Form.Item
            name="name"
            label={t('workspace.template_name')}
            rules={[{ required: true, message: t('workspace.template_name_placeholder') }]}
          >
            <Input placeholder={t('workspace.template_name_placeholder')} />
          </Form.Item>

          <Form.Item name="description" label={t('common.description')}>
            <Input.TextArea rows={3} placeholder="请输入描述（可选）" />
          </Form.Item>

          <Form.Item name="display_category" label="应用分类" rules={[{ required: true, message: '请选择应用分类' }]}>
            <Select placeholder="请选择应用分类" allowClear={false} loading={categoryLoading}>
              {categoryOptions
                .map((item) => {
                  const value = (item.value || '').trim();
                  if (!value) return null;
                  const label = (item.name || value).trim();
                  return { value, label };
                })
                .filter(Boolean)
                .map((item) => (
                  <Select.Option key={item!.value} value={item!.value}>
                    {item!.label}
                  </Select.Option>
                ))}
            </Select>
          </Form.Item>

          <Form.Item name="display_tags" label="应用标签" rules={[{ required: true, message: '请选择应用标签' }]}>
            <Select
              mode="multiple"
              placeholder="请选择应用标签"
              allowClear
              loading={tagLoading}
              optionFilterProp="label"
              options={tagOptions
                .map((item) => {
                  const value = (item.value || '').trim();
                  if (!value) return null;
                  const label = (item.name || value).trim();
                  return { value, label };
                })
                .filter(Boolean) as { value: string; label: string }[]}
            />
          </Form.Item>

          <Form.Item name="display_icon_url" label="应用图标" rules={[{ required: true, message: '请上传应用图标' }]}>
            <ImageUpload />
          </Form.Item>

          <Form.Item name="display_order" label="展示排序">
            <InputNumber placeholder="数字越小越靠前" style={{ width: '100%' }} />
          </Form.Item>

          <Form.Item name="welcome_content" label="欢迎内容">
            <Input.TextArea rows={4} placeholder="欢迎页内容 支持 Markdown 格式，新对话时展示" />
          </Form.Item>

          <Form.Item label="示例问题">
            <Form.List name="example_questions">
              {(fields, { add, remove }) => (
                <>
                  {fields.map((field) => {
                    const { key, ...restField } = field;
                    return (
                      <div
                        key={key}
                        className={isMobile ? shareFormStyles.exampleRowMobile : undefined}
                        style={{
                          display: 'flex',
                          gap: 8,
                          alignItems: 'flex-start',
                          width: '100%',
                          marginBottom: 8,
                        }}
                      >
                        <div style={{ flex: '0 0 26%', minWidth: 96, maxWidth: 200 }}>
                          <Form.Item {...restField} name={[field.name, 'title']} noStyle>
                            <Input placeholder="短标题" style={{ width: '100%' }} />
                          </Form.Item>
                        </div>
                        <div style={{ flex: 1, minWidth: 0 }}>
                          <Form.Item {...restField} name={[field.name, 'content']} noStyle>
                            <Input placeholder="提示内容" style={{ width: '100%' }} />
                          </Form.Item>
                        </div>
                        <Button
                          className={isMobile ? shareFormStyles.exampleRowMobileDelete : undefined}
                          style={{ flexShrink: 0 }}
                          onClick={() => remove(field.name)}
                        >
                          删除
                        </Button>
                      </div>
                    );
                  })}
                  {fields.length < 6 && (
                    <Button type="dashed" onClick={() => add()} block>
                      添加示例问题（最多6个）
                    </Button>
                  )}
                </>
              )}
            </Form.List>
          </Form.Item>
        </Form>
        )}

        {isPersonal && (
          <div style={{ marginTop: 16, display: 'flex', justifyContent: 'flex-end' }}>
            <Button type="primary" loading={saving} onClick={handleSave}>
              保存
            </Button>
          </div>
        )}
      </Card>
    </div>
  );
}
