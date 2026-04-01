import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Tag, Typography, Empty, Spin, Button, Modal, Form, Input, Select, InputNumber, message, Popconfirm } from 'antd';
import { PlusOutlined, MessageOutlined, SettingOutlined, ShareAltOutlined, DeleteOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { workspacesApi } from '@/api/modules/user/workspaces';
import ShareWorkspaceModal from '@/components/ShareWorkspaceModal';
import ImageUpload from '@/components/ImageUpload';
import shareFormStyles from '@/components/ShareWorkspaceModal/index.module.css';
import type { Workspace } from '@/api/types';
import { APP_CATEGORY_VALUES } from '@/constants/appCategory';

export default function WorkspacesPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [form] = Form.useForm();
  const [shareTarget, setShareTarget] = useState<Workspace | null>(null);

  const load = () => {
    setLoading(true);
    workspacesApi
      .list()
      .then((list) => setWorkspaces(list.filter((ws) => ws.type === 'personal_instance')))
      .catch(() => message.error('加载失败'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    workspacesApi
      .list()
      .then((list) => {
        if (!cancelled) {
          setWorkspaces(list.filter((ws) => ws.type === 'personal_instance'));
        }
      })
      .catch(() => {
        if (!cancelled) message.error('加载失败');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const createFormLayout = {
    labelCol: { flex: '0 0 6em' },
    wrapperCol: { flex: 1, minWidth: 0 },
  } as const;

  const createModalStyles = {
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
      paddingTop: 32,
      paddingRight: 32,
    },
  };

  useEffect(() => {
    if (modalOpen) {
      form.setFieldsValue({
        app_tags: ['智能问数'],
      });
    }
  }, [modalOpen, form]);

  const handleCreate = async () => {
    try {
      const values = await form.validateFields();
      setCreating(true);
      const result = await workspacesApi.createWorkspace(values);
      message.success(t('workspace.create_success'));
      setModalOpen(false);
      form.resetFields();
      navigate(`/user/workspaces/${result.workspace_id}`);
    } catch (err: any) {
      if (err?.errorFields) return; // form validation
      message.error(t('workspace.create_fail'));
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (wsId: number) => {
    try {
      await workspacesApi.deleteWorkspace(wsId);
      message.success(t('common.success'));
      load();
    } catch {
      message.error(t('common.error'));
    }
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <Typography.Title level={3} style={{ margin: 0 }}>{t('workspace.title')}</Typography.Title>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)}>
          {t('workspace.create')}
        </Button>
      </div>

      {workspaces.length === 0 ? (
        <Empty description={t('workspace.empty')} />
      ) : (
        <Row gutter={[16, 16]}>
          {workspaces.map((ws) => (
            <Col xs={24} sm={12} md={8} lg={6} key={ws.id}>
              <Card
                hoverable
                onClick={() => navigate(`/user/workspaces/${ws.id}/chat`)}
                actions={[
                  <Button key="chat" type="link" icon={<MessageOutlined />}
                    onClick={(e) => { e.stopPropagation(); navigate(`/user/workspaces/${ws.id}/chat`); }}>
                    {t('workspace.enter_chat')}
                  </Button>,
                  <Button key="config" type="link" icon={<SettingOutlined />}
                    onClick={(e) => { e.stopPropagation(); navigate(`/user/workspaces/${ws.id}/config`); }}>
                    {t('workspace.configure')}
                  </Button>,
                  <Button key="share" type="link" icon={<ShareAltOutlined />}
                    onClick={(e) => { e.stopPropagation(); setShareTarget(ws); }}>
                    {t('workspace.share_to_plaza')}
                  </Button>,
                  <Popconfirm key="delete" title="确定删除该工作区？" onConfirm={() => handleDelete(ws.id)}
                    onPopupClick={(e) => e.stopPropagation()}>
                    <Button type="link" danger icon={<DeleteOutlined />}
                      onClick={(e) => e.stopPropagation()}>
                      {t('common.delete')}
                    </Button>
                  </Popconfirm>,
                ]}
              >
                <Card.Meta
                  title={ws.name || `Agent #${ws.id}`}
                  description={
                    <>
                      {ws.source_template_id ? (
                        <Tag color="blue">{t('workspace.source_plaza')}{ws.template_name ? `: ${ws.template_name}` : ''}</Tag>
                      ) : (
                        <Tag color="green">{t('workspace.source_custom')}</Tag>
                      )}
                      <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 4 }}>
                        {new Date(ws.created_at).toLocaleDateString()}
                      </Typography.Text>
                    </>
                  }
                />
              </Card>
            </Col>
          ))}
        </Row>
      )}

      <Modal
        title={t('workspace.create_title')}
        open={modalOpen}
        onOk={handleCreate}
        onCancel={() => { setModalOpen(false); form.resetFields(); }}
        confirmLoading={creating}
        width={720}
        centered
        styles={createModalStyles}
      >
        <Form
          className={shareFormStyles.form}
          form={form}
          layout="horizontal"
          labelAlign="right"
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

          <Form.Item name="app_category" label="应用分类" rules={[{ required: true, message: '请选择应用分类' }]}>
            <Select placeholder="请选择应用分类" allowClear={false}>
              {APP_CATEGORY_VALUES.map((v) => (
                <Select.Option key={v} value={v}>
                  {v}
                </Select.Option>
              ))}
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
        </Form>
      </Modal>

      <ShareWorkspaceModal
        open={!!shareTarget}
        workspace={shareTarget}
        onClose={() => setShareTarget(null)}
      />
    </div>
  );
}
