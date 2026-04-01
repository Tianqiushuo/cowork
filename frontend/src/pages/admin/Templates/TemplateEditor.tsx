import { useState, useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Card, Form, Input, Button, message, Space, Spin, Select, InputNumber } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminTemplatesApi } from '@/api/modules/admin/templates';
import ImageUpload from '@/components/ImageUpload';
import { sysDictApi, type SysDictItem } from '@/api/modules/user/sysDict';

const { TextArea } = Input;
const APP_LAYER_DICT_TYPE = 'AI智能体应用分层';
const APP_TAG_DICT_TYPE = 'AI智能体应用标签';
let cachedCategoryOptions: SysDictItem[] | null = null;
let cachedTagOptions: SysDictItem[] | null = null;
let dictsLoadingPromise: Promise<{ categories: SysDictItem[]; tags: SysDictItem[] }> | null = null;

function loadTemplateDictsOnce() {
  if (cachedCategoryOptions && cachedTagOptions) {
    return Promise.resolve({ categories: cachedCategoryOptions, tags: cachedTagOptions });
  }
  if (!dictsLoadingPromise) {
    dictsLoadingPromise = Promise.all([
      sysDictApi.listByTypeName(APP_LAYER_DICT_TYPE),
      sysDictApi.listByTypeName(APP_TAG_DICT_TYPE),
    ]).then(([categories, tags]) => {
      cachedCategoryOptions = categories;
      cachedTagOptions = tags;
      return { categories, tags };
    }).finally(() => {
      dictsLoadingPromise = null;
    });
  }
  return dictsLoadingPromise;
}

export default function TemplateEditor() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [categoryOptions, setCategoryOptions] = useState<SysDictItem[]>([]);
  const [categoryLoading, setCategoryLoading] = useState(false);
  const [tagOptions, setTagOptions] = useState<SysDictItem[]>([]);
  const [tagLoading, setTagLoading] = useState(false);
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

  useEffect(() => {
    let cancelled = false;
    setCategoryLoading(true);
    setTagLoading(true);
    loadTemplateDictsOnce()
      .then(({ categories, tags }) => {
        if (cancelled) return;
        setCategoryOptions(categories);
        setTagOptions(tags);
      })
      .catch(() => {
        if (!cancelled) {
          setCategoryOptions([]);
          setTagOptions([]);
          message.error('模板字典加载失败');
        }
      })
      .finally(() => {
        if (!cancelled) {
          setCategoryLoading(false);
          setTagLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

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
          <Select placeholder="请选择应用分类" allowClear showSearch optionFilterProp="children" loading={categoryLoading}>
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
        <Form.Item label="应用标签" name="display_tags">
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
