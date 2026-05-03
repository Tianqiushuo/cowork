import { useState, useEffect } from 'react';
import { Modal, Form, Input, Select, InputNumber, Button, message, Grid } from 'antd';
import { useTranslation } from 'react-i18next';
import DepartmentTreeSelect from '@/components/DepartmentTreeSelect';
import ImageUpload from '@/components/ImageUpload';
import { userReviewsApi } from '@/api/modules/user/reviews';
import { adminUsersApi } from '@/api/modules/admin/users';
import type { SysDictItem } from '@/api/modules/user/sysDict';
import type { HrmSysDeptOrgNode } from '@/api/modules/user/hrmSysDept';
import type { Workspace, User } from '@/api/types';
import styles from './index.module.css';

interface ShareWorkspaceModalProps {
  open: boolean;
  /** 当前要分享的工作区；用于预填创建时写入的展示信息 */
  workspace: Workspace | null;
  onClose: () => void;
  onSuccess?: () => void;
  categoryOptions?: SysDictItem[];
  categoryLoading?: boolean;
  tagOptions?: SysDictItem[];
  tagLoading?: boolean;
  deptOrgTree?: HrmSysDeptOrgNode[];
  deptLoading?: boolean;
}

function defaultShareFormValues(ws: Workspace | null) {
  const cfg = ws?.instance_config;
  const tags =
    (Array.isArray(cfg?.display_tags) && cfg.display_tags.length > 0
      ? cfg.display_tags
      : []);
  const questions = Array.isArray(cfg?.example_questions) ? cfg.example_questions : undefined;
  return {
    name: ws?.name ?? '',
    description: ws?.description ?? '',
    display_category: cfg?.display_category,
    display_tags: tags,
    display_icon_url: cfg?.display_icon_url,
    display_order: cfg?.display_order,
    welcome_content: cfg?.welcome_content,
    example_questions: questions && questions.length > 0 ? questions : undefined,
  };
}

export default function ShareWorkspaceModal({
  open,
  workspace,
  onClose,
  onSuccess,
  categoryOptions = [],
  categoryLoading = false,
  tagOptions = [],
  tagLoading = false,
  deptOrgTree,
  deptLoading = false,
}: ShareWorkspaceModalProps) {
  const workspaceId = workspace?.id ?? 0;
  const { t } = useTranslation();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [userOptions, setUserOptions] = useState<{ label: string; value: string }[]>([]);
  const [userSearching, setUserSearching] = useState(false);
  const screens = Grid.useBreakpoint();
  /** 与 UserLayout 一致：md 未就绪时先按桌面，避免首屏误判 */
  const isMobile = screens.md === false;

  /** 桌面：标签列约 6em；移动端：纵向表单项由 antd 默认占满宽 */
  const formItemLayout = isMobile
    ? {}
    : ({
        labelCol: { flex: '0 0 6em' },
        wrapperCol: { flex: 1 },
      } as const);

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
      paddingTop: isMobile ? 16 : 32,
      paddingRight: isMobile ? 16 : 32,
      paddingLeft: isMobile ? 16 : undefined,
    },
  };

  useEffect(() => {
    if (open && workspace) {
      form.setFieldsValue(defaultShareFormValues(workspace));
    }
  }, [open, workspace, form]);

  let userSearchTimer: ReturnType<typeof setTimeout> | null = null;
  const handleUserSearch = (keyword: string) => {
    if (userSearchTimer) clearTimeout(userSearchTimer);
    if (!keyword.trim()) return;
    userSearchTimer = setTimeout(async () => {
      setUserSearching(true);
      try {
        const res = await adminUsersApi.list(1, 50, undefined, keyword.trim());
        setUserOptions(
          res.items.map((u: User) => ({ label: u.user_code ? `${u.name} (${u.user_code})` : u.name, value: String(u.id) })),
        );
      } catch { /* ignore */ }
      finally { setUserSearching(false); }
    }, 300);
  };

  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      const deptIds: string[] = values.suggested_scope_ids ?? [];
      const userIds: string[] = values.suggested_user_ids ?? [];
      if (deptIds.length === 0 && userIds.length === 0) {
        message.warning('部门和人员至少选择一项');
        return;
      }
      setLoading(true);
      await userReviewsApi.submit({
        workspace_id: workspaceId,
        ...values,
        suggested_scope_type: 'department',
        suggested_scope_ids: deptIds.length > 0 ? deptIds : undefined,
        suggested_user_ids: userIds.length > 0 ? userIds : undefined,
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
      width={isMobile ? 'calc(100vw - 32px)' : 720}
      styles={modalStyles}
      centered
    >
      <Form
        className={isMobile ? undefined : styles.formDesktop}
        form={form}
        layout={isMobile ? 'vertical' : 'horizontal'}
        labelAlign={isMobile ? 'left' : 'right'}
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

        <Form.Item
          name="suggested_scope_ids"
          label={t('workspace.select_departments')}
        >
          <DepartmentTreeSelect orgTree={deptOrgTree} loading={deptLoading} />
        </Form.Item>

        <Form.Item name="suggested_user_ids" label="指定人员">
          <Select
            mode="multiple"
            placeholder="搜索姓名添加人员"
            filterOption={false}
            showSearch
            loading={userSearching}
            onSearch={handleUserSearch}
            options={userOptions}
            notFoundContent={userSearching ? '搜索中...' : '输入姓名搜索'}
          />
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
                {fields.map((field) => {
                  const { key, ...restField } = field;
                  return (
                  <div
                    key={key}
                    className={isMobile ? styles.exampleRowMobile : undefined}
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
                      className={isMobile ? styles.exampleRowMobileDelete : undefined}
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
    </Modal>
  );
}
