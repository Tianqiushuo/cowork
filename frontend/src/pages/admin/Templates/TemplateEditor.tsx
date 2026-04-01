import { useState, useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Card, Form, Input, Button, message, Space, Spin, Select, InputNumber } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminTemplatesApi } from '@/api/modules/admin/templates';
import ImageUpload from '@/components/ImageUpload';
import { APP_CATEGORY_VALUES } from '@/constants/appCategory';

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
        form.setFieldsValue({
          name: tpl.name,
          description: tpl.description,
          display_category: tpl.display_category,
          display_tags: tpl.display_tags,
          display_icon_url: tpl.display_icon_url,
          display_order: tpl.display_order,
          display_link: tpl.display_link,
          welcome_content: tpl.welcome_content,
          example_questions: tpl.example_questions,
        });
      })
      .catch(() => { message.error('加载失败'); navigate('/admin/templates'); })
      .finally(() => setLoading(false));
  }, [id, form, navigate]);

  const onFinish = async (values: Record<string, unknown>) => {
    setSaving(true);
    try {
      await adminTemplatesApi.update(Number(id), {
        name: values.name,
        description: values.description,
        display_category: values.display_category,
        display_tags: values.display_tags,
        display_icon_url: values.display_icon_url,
        display_order: values.display_order,
        display_link: values.display_link,
        welcome_content: values.welcome_content,
        example_questions: values.example_questions,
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
        <Form.Item label="应用分类" name="display_category" rules={[{ required: true, message: '请选择应用分类' }]}>
          <Select placeholder="请选择应用分类" allowClear showSearch optionFilterProp="children">
            {APP_CATEGORY_VALUES.map((v) => (
              <Select.Option key={v} value={v}>
                {v}
              </Select.Option>
            ))}
          </Select>
        </Form.Item>
        <Form.Item label="应用标签" name="display_tags">
          <Select mode="tags" placeholder="选择或输入标签，按回车新增">
            <Select.Option value="智能问数">智能问数</Select.Option>
            <Select.Option value="移动办公">移动办公</Select.Option>
            <Select.Option value="数字助理">数字助理</Select.Option>
          </Select>
        </Form.Item>
        <Form.Item label="应用图标" name="display_icon_url">
          <ImageUpload />
        </Form.Item>
        <Form.Item label="展示排序" name="display_order">
          <InputNumber placeholder="数字越小越靠前" style={{ width: '100%' }} />
        </Form.Item>
        <Form.Item label="应用链接" name="display_link">
          <Input placeholder="https://..." />
        </Form.Item>
        <Form.Item label="欢迎页内容" name="welcome_content">
          <TextArea rows={4} placeholder="支持 Markdown 格式" />
        </Form.Item>
        <Form.Item label="示例问题（最多6个）">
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
                    添加示例问题
                  </Button>
                )}
              </>
            )}
          </Form.List>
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
