import { useState, useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Card, Form, Input, Button, message, Space, Spin } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminTemplatesApi } from '@/api/modules/admin/templates';

const { TextArea } = Input;

export default function TemplateEditor() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm();

  useEffect(() => {
    if (!id) { navigate('/admin/templates'); return; }
    adminTemplatesApi.get(Number(id))
      .then((tpl) => {
        form.setFieldsValue({ name: tpl.name, description: tpl.description, category: tpl.category });
      })
      .catch(() => { message.error('加载失败'); navigate('/admin/templates'); })
      .finally(() => setLoading(false));
  }, [id, form, navigate]);

  const onFinish = async (values: Record<string, string>) => {
    setSaving(true);
    try {
      await adminTemplatesApi.update(Number(id), {
        name: values.name,
        description: values.description,
        category: values.category,
      });
      message.success(t('common.success'));
      navigate('/admin/templates');
    } catch {
      message.error(t('common.error'));
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <Card title="编辑模板">
      <Form form={form} layout="vertical" onFinish={onFinish} style={{ maxWidth: 800 }}>
        <Form.Item label={t('common.name')} name="name" rules={[{ required: true }]}>
          <Input placeholder="模板名称" />
        </Form.Item>
        <Form.Item label={t('common.description')} name="description">
          <TextArea rows={3} placeholder="模板描述" />
        </Form.Item>
        <Form.Item label="分类" name="category">
          <Input placeholder="如: 数据分析、客服、写作" />
        </Form.Item>
        <Form.Item>
          <Space>
            <Button type="primary" htmlType="submit" loading={saving}>{t('common.save')}</Button>
            <Button onClick={() => navigate('/admin/templates')}>{t('common.cancel')}</Button>
          </Space>
        </Form.Item>
      </Form>
    </Card>
  );
}
