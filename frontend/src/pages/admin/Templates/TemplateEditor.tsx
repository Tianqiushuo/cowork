import { useState, useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Card, Form, Input, Button, message, Space, Spin, Select, InputNumber, Grid } from 'antd';
import { useTranslation } from 'react-i18next';
import { adminTemplatesApi } from '@/api/modules/admin/templates';
import { adminUsersApi } from '@/api/modules/admin/users';
import ImageUpload from '@/components/ImageUpload';
import DepartmentTreeSelect from '@/components/DepartmentTreeSelect';
import { loadDeptOrgTreeOnce } from '@/api/modules/user/hrmSysDept';
import type { HrmSysDeptOrgNode } from '@/api/modules/user/hrmSysDept';
import { loadTemplateFormDictsOnce, type SysDictItem } from '@/api/modules/user/sysDict';
import type { User } from '@/api/types';
import styles from './index.module.css';

const { TextArea } = Input;

function userLabel(u: User): string {
  return u.user_code ? `${u.name} (${u.user_code})` : u.name;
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
  const [deptOrgTree, setDeptOrgTree] = useState<HrmSysDeptOrgNode[] | undefined>(undefined);
  const [deptLoading, setDeptLoading] = useState(false);
  const [userOptions, setUserOptions] = useState<{ label: string; value: string }[]>([]);
  const [userSearching, setUserSearching] = useState(false);
  const [form] = Form.useForm();
  const screens = Grid.useBreakpoint();
  const isMobile = screens.md === false;
  const formItemLayout = isMobile
    ? {}
    : ({
        labelCol: { flex: '0 0 6em' },
        wrapperCol: { flex: 1 },
      } as const);

  useEffect(() => {
    if (!id) { navigate('/admin/templates'); return; }
    adminTemplatesApi.get(Number(id))
      .then(async (tpl) => {
        const perms = tpl.permissions || [];
        const deptIds = perms
          .filter((p) => (p as { grantee_type?: string }).grantee_type === 'department')
          .map((p) => String((p as { grantee_id?: string }).grantee_id || '').trim())
          .filter(Boolean);
        const userIds = perms
          .filter((p) => (p as { grantee_type?: string }).grantee_type === 'user')
          .map((p) => String((p as { grantee_id?: string }).grantee_id || '').trim())
          .filter(Boolean);
        const hasAll = perms.some((p) => (p as { grantee_type?: string }).grantee_type === 'all');
        if (hasAll && deptIds.length === 0 && userIds.length === 0) {
          message.warning(
            '当前模板为全公司可见。保存将按下方所选部门/人员重写权限；不选则无人可见。',
          );
        }
        if (userIds.length > 0) {
          const userPerms = perms.filter((p) => (p as { grantee_type?: string }).grantee_type === 'user');
          setUserOptions(userPerms.map((p) => {
            const name = (p as { grantee_name?: string }).grantee_name;
            const code = (p as { grantee_user_code?: string }).grantee_user_code;
            const label = name ? (code ? `${name} (${code})` : name) : (p as { grantee_id: string }).grantee_id;
            return { label, value: (p as { grantee_id: string }).grantee_id };
          }));
        }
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
          department_ids: deptIds,
          user_ids: userIds,
        });
      })
      .catch(() => { message.error('加载失败'); navigate('/admin/templates'); })
      .finally(() => setLoading(false));
  }, [id, form, navigate]);

  useEffect(() => {
    let cancelled = false;
    setCategoryLoading(true);
    setTagLoading(true);
    loadTemplateFormDictsOnce()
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

  useEffect(() => {
    let cancelled = false;
    setDeptLoading(true);
    loadDeptOrgTreeOnce()
      .then((tree) => {
        if (!cancelled) setDeptOrgTree(tree);
      })
      .catch(() => {
        if (!cancelled) setDeptOrgTree([]);
      })
      .finally(() => {
        if (!cancelled) setDeptLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const onFinish = async (values: Record<string, unknown>) => {
    setSaving(true);
    try {
      const deptRaw = values.department_ids;
      const department_ids = Array.isArray(deptRaw)
        ? deptRaw.map((x) => String(x ?? '').trim()).filter(Boolean)
        : [];
      const userRaw = values.user_ids;
      const user_ids = Array.isArray(userRaw)
        ? userRaw.map((x) => String(x ?? '').trim()).filter(Boolean)
        : [];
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
        department_ids,
        user_ids,
      });
      message.success(t('common.success'));
      navigate('/admin/templates');
    } catch {
      message.error(t('common.error'));
    } finally {
      setSaving(false);
    }
  };

  let userSearchTimer: ReturnType<typeof setTimeout> | null = null;
  const handleUserSearch = (keyword: string) => {
    if (userSearchTimer) clearTimeout(userSearchTimer);
    if (!keyword.trim()) return;
    userSearchTimer = setTimeout(async () => {
      setUserSearching(true);
      try {
        const res = await adminUsersApi.list(1, 50, undefined, keyword.trim());
        setUserOptions((prev) => {
          const existing = new Map(prev.map((o) => [o.value, o]));
          res.items.forEach((u: User) => existing.set(String(u.id), { label: userLabel(u), value: String(u.id) }));
          return Array.from(existing.values());
        });
      } catch { /* ignore */ }
      finally { setUserSearching(false); }
    }, 300);
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <Card title="编辑模板">
      <Form
        className={isMobile ? undefined : styles.formDesktop}
        form={form}
        layout={isMobile ? 'vertical' : 'horizontal'}
        labelAlign={isMobile ? 'left' : 'right'}
        colon={false}
        labelWrap
        {...formItemLayout}
        onFinish={onFinish}
        style={{ maxWidth: 860 }}
      >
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
        <Form.Item
          name="department_ids"
          label={t('workspace.select_departments')}
        >
          <DepartmentTreeSelect orgTree={deptOrgTree} loading={deptLoading} />
        </Form.Item>
        <Form.Item name="user_ids" label="指定人员">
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
        <Form.Item label="应用链接" name="display_link">
          <Input placeholder="https://..." />
        </Form.Item>
        <Form.Item label="欢迎页内容" name="welcome_content">
          <TextArea rows={4} placeholder="支持 Markdown 格式" />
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
