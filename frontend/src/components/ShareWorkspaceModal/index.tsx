import { useState, useEffect } from 'react';
import { Modal, Form, Input, Radio, message } from 'antd';
import { useTranslation } from 'react-i18next';
import DepartmentTreeSelect from '@/components/DepartmentTreeSelect';
import { userReviewsApi } from '@/api/modules/user/reviews';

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
  const [scopeType, setScopeType] = useState<string>('department');

  useEffect(() => {
    if (open) {
      form.setFieldsValue({
        name: workspaceName || '',
        suggested_scope_type: 'department',
      });
      setScopeType('department');
    }
  }, [open, workspaceName, form]);

  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      setLoading(true);
      await userReviewsApi.submit({
        workspace_id: workspaceId,
        ...values,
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
      title={t('workspace.share_title')}
      open={open}
      onOk={handleSubmit}
      onCancel={onClose}
      confirmLoading={loading}
      width={520}
    >
      <Form form={form} layout="vertical">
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

        <Form.Item name="category" label="分类">
          <Input placeholder="请输入分类（可选）" />
        </Form.Item>

        <Form.Item name="suggested_scope_type" label={t('workspace.visible_scope')}>
          <Radio.Group onChange={(e) => setScopeType(e.target.value)}>
            <Radio value="all">{t('workspace.scope_all')}</Radio>
            <Radio value="department">{t('workspace.scope_department')}</Radio>
          </Radio.Group>
        </Form.Item>

        {scopeType === 'department' && (
          <Form.Item
            name="suggested_scope_ids"
            label={t('workspace.select_departments')}
            rules={[{ required: true, message: '请选择部门' }]}
          >
            <DepartmentTreeSelect />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}
