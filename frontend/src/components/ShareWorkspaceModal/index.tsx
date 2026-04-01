import { useState, useEffect } from 'react';
import { Modal, Form, Input, Select, InputNumber, Button, message } from 'antd';
import { useTranslation } from 'react-i18next';
import DepartmentTreeSelect from '@/components/DepartmentTreeSelect';
import ImageUpload from '@/components/ImageUpload';
import { userReviewsApi } from '@/api/modules/user/reviews';
import { sysDictApi, type SysDictItem } from '@/api/modules/user/sysDict';
import type { Workspace } from '@/api/types';
import styles from './index.module.css';

const APP_LAYER_DICT_TYPE = 'AI智能体应用分层';

/** 将 instance_config 里存的分类（可能是 value 或历史 name）规范为字典 value，供 Select 反查展示 */
function resolveDisplayCategoryValue(
  raw: unknown,
  options: SysDictItem[],
): string | undefined {
  if (raw === undefined || raw === null) return undefined;
  const s = String(raw).trim();
  if (!s) return undefined;
  const byValue = options.find((o) => (o.value || '').trim() === s);
  if (byValue) {
    const v = (byValue.value || '').trim();
    return v || undefined;
  }
  const byName = options.find((o) => (o.name || '').trim() === s);
  if (byName) {
    const v = (byName.value || '').trim();
    return v || undefined;
  }
  return s;
}

interface ShareWorkspaceModalProps {
  open: boolean;
  /** 当前要分享的工作区；用于预填创建时写入的展示信息 */
  workspace: Workspace | null;
  onClose: () => void;
  onSuccess?: () => void;
}

function defaultShareFormValues(ws: Workspace | null) {
  const cfg = ws?.instance_config;
  const tags =
    Array.isArray(cfg?.app_tags) && cfg.app_tags.length > 0 ? cfg.app_tags : ['智能问数'];
  const questions = Array.isArray(cfg?.example_questions) ? cfg.example_questions : undefined;
  return {
    name: ws?.name ?? '',
    description: ws?.description ?? '',
    display_category: cfg?.app_category,
    display_tags: tags,
    display_icon_url: ws?.avatar_url || undefined,
    display_order: cfg?.display_order,
    welcome_content: cfg?.welcome_content,
    example_questions: questions && questions.length > 0 ? questions : undefined,
  };
}

export default function ShareWorkspaceModal({ open, workspace, onClose, onSuccess }: ShareWorkspaceModalProps) {
  const workspaceId = workspace?.id ?? 0;
  const { t } = useTranslation();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [categoryOptions, setCategoryOptions] = useState<SysDictItem[]>([]);
  const [categoryLoading, setCategoryLoading] = useState(false);
  /** 标签列约 5 个汉字宽；输入区占满剩余宽度 */
  const formItemLayout = {
    labelCol: { flex: '0 0 6em' },
    wrapperCol: { flex: 1, minWidth: 0 },
  } as const;

  /** 弹框整体不超过视口 80%，仅中间区域滚动，标题与底部按钮固定 */
  const modalStyles = {
    content: {
      maxHeight: '80vh',
      display: 'flex',
      flexDirection: 'column' as const,
      overflow: 'hidden',
    },
    body: {
      flex: 1,
      minHeight: 0,
      overflowY: 'auto' as const,
      /* 首行与标题区留白加大；右侧与滚动条留出间距（antd 默认约 24px） */
      paddingTop: 32,
      paddingRight: 32,
    },
  };

  useEffect(() => {
    if (open && workspace) {
      form.setFieldsValue(defaultShareFormValues(workspace));
    }
  }, [open, workspace, form]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setCategoryLoading(true);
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
    return () => {
      cancelled = true;
    };
  }, [open]);

  /** 字典异步到达后：用 value/name 反查，并再次写入字段，避免 Select 先设值后无 options 不展示标签 */
  useEffect(() => {
    if (!open || !workspace || categoryLoading) return;
    const raw = defaultShareFormValues(workspace).display_category;
    const resolved = resolveDisplayCategoryValue(raw, categoryOptions);
    if (resolved !== undefined) {
      form.setFieldValue('display_category', resolved);
    }
  }, [open, workspace, categoryOptions, categoryLoading, form]);

  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      setLoading(true);
      await userReviewsApi.submit({
        workspace_id: workspaceId,
        ...values,
        suggested_scope_type: 'department',
      });
      message.success(t('workspace.share_success'));
      form.resetFields();
      onClose();
      onSuccess?.();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(t('workspace.share_fail'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal
      title={
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span>{t('workspace.share_title')}</span>
        </div>
      }
      open={open}
      onOk={handleSubmit}
      onCancel={onClose}
      confirmLoading={loading}
      width={720}
      styles={modalStyles}
      centered
    >
      <Form
        className={styles.form}
        form={form}
        layout="horizontal"
        labelAlign="right"
        colon={false}
        labelWrap
        {...formItemLayout}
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
          <Select
            placeholder="请选择应用分类"
            allowClear={false}
            loading={categoryLoading}
            showSearch
            optionFilterProp="label"
            options={categoryOptions
              .map((item) => {
                const value = (item.value || '').trim();
                if (!value) return null;
                const label = (item.name || value).trim();
                return { value, label };
              })
              .filter(Boolean) as { value: string; label: string }[]}
          />
        </Form.Item>

        <Form.Item name="display_tags" label="应用标签" rules={[{ required: true, message: '请选择或输入标签' }]}>
          <Select mode="tags" placeholder="选择或输入标签，按回车新增">
            <Select.Option value="智能问数">智能问数</Select.Option>
            <Select.Option value="移动办公">移动办公</Select.Option>
            <Select.Option value="数字助理">数字助理</Select.Option>
          </Select>
        </Form.Item>

        <Form.Item name="display_icon_url" label="应用图标" rules={[{ required: true, message: '请上传应用图标' }]}>
          <ImageUpload />
        </Form.Item>

        <Form.Item name="display_order" label="展示排序">
          <InputNumber placeholder="数字越小越靠前" style={{ width: '100%' }} />
        </Form.Item>

        <Form.Item name="display_link" label="应用链接">
          <Input placeholder="https://..." />
        </Form.Item>

        <Form.Item name="welcome_content" label="欢迎内容">
          <Input.TextArea rows={4} placeholder="欢迎页内容 支持 Markdown 格式，新对话时展示" />
        </Form.Item>

        <Form.Item label="示例问题">
          <Form.List name="example_questions">
            {(fields, { add, remove }) => (
              <>
                {fields.map((field) => (
                  <div
                    key={field.key}
                    style={{ display: 'flex', gap: 8, alignItems: 'flex-start', width: '100%', marginBottom: 8 }}
                  >
                    <div style={{ flex: '0 0 26%', minWidth: 96, maxWidth: 200 }}>
                      <Form.Item {...field} name={[field.name, 'title']} noStyle>
                        <Input placeholder="短标题" style={{ width: '100%' }} />
                      </Form.Item>
                    </div>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <Form.Item {...field} name={[field.name, 'content']} noStyle>
                        <Input placeholder="提示内容" style={{ width: '100%' }} />
                      </Form.Item>
                    </div>
                    <Button style={{ flexShrink: 0 }} onClick={() => remove(field.name)}>删除</Button>
                  </div>
                ))}
                {fields.length < 6 && (
                  <Button type="dashed" onClick={() => add()} block>
                    添加示例问题（最多6个）
                  </Button>
                )}
              </>
            )}
          </Form.List>
        </Form.Item>

        <Form.Item
          name="suggested_scope_ids"
          label={t('workspace.select_departments')}
          rules={[{ required: true, message: '请选择部门' }]}
        >
          <DepartmentTreeSelect />
        </Form.Item>
      </Form>
    </Modal>
  );
}
