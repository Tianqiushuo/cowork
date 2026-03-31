import { useState, useEffect } from 'react';
import { Modal, Form, Input, Select, InputNumber, Space, Button, message } from 'antd';
import { useTranslation } from 'react-i18next';
import DepartmentTreeSelect from '@/components/DepartmentTreeSelect';
import ImageUpload from '@/components/ImageUpload';
import { userReviewsApi } from '@/api/modules/user/reviews';
import styles from './index.module.css';

interface ShareWorkspaceModalProps {
  open: boolean;
  workspaceId: number;
  workspaceName?: string;
  onClose: () => void;
  onSuccess?: () => void;
}

export default function ShareWorkspaceModal({ open, workspaceId, workspaceName, onClose, onSuccess }: ShareWorkspaceModalProps) {
  const { t } = useTranslation();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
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
    if (open) {
      form.setFieldsValue({
        name: workspaceName || '',
        app_tags: ['智能问数'],
      });
    }
  }, [open, workspaceName, form]);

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

        <Form.Item name="app_category" label="应用分类" rules={[{ required: true, message: '请选择应用分类' }]}>
          <Select placeholder="请选择应用分类">
            <Select.Option value="大市场">大市场</Select.Option>
            <Select.Option value="供应链">供应链</Select.Option>
            <Select.Option value="财经">财经</Select.Option>
            <Select.Option value="人资">人资</Select.Option>
            <Select.Option value="办公">办公</Select.Option>
            <Select.Option value="其他">其他</Select.Option>
          </Select>
        </Form.Item>

        <Form.Item name="app_tags" label="应用标签" rules={[{ required: true, message: '请选择或输入标签' }]}>
          <Select mode="tags" placeholder="选择或输入标签，按回车新增">
            <Select.Option value="智能问数">智能问数</Select.Option>
            <Select.Option value="移动办公">移动办公</Select.Option>
            <Select.Option value="数字助理">数字助理</Select.Option>
          </Select>
        </Form.Item>

        <Form.Item name="app_icon_url" label="应用图标" rules={[{ required: true, message: '请上传应用图标' }]}>
          <ImageUpload />
        </Form.Item>

        <Form.Item name="display_order" label="展示排序">
          <InputNumber placeholder="数字越小越靠前" style={{ width: '100%' }} />
        </Form.Item>

        <Form.Item name="app_link" label="应用链接">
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
                  <Space key={field.key} style={{ display: 'flex', marginBottom: 8 }} align="baseline">
                    <Form.Item {...field} name={[field.name, 'title']} noStyle>
                      <Input placeholder="短标题" style={{ width: 120 }} />
                    </Form.Item>
                    <Form.Item {...field} name={[field.name, 'content']} noStyle>
                      <Input placeholder="提示内容" style={{ width: 280 }} />
                    </Form.Item>
                    <Button onClick={() => remove(field.name)}>删除</Button>
                  </Space>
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
