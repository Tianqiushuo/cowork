import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Tag, Typography, Empty, Spin, Button, Modal, Form, Input, message, Popconfirm } from 'antd';
import { PlusOutlined, MessageOutlined, SettingOutlined, ShareAltOutlined, DeleteOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { workspacesApi } from '@/api/modules/user/workspaces';
import ShareWorkspaceModal from '@/components/ShareWorkspaceModal';
import type { Workspace } from '@/api/types';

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
    workspacesApi.list()
      .then((list) => setWorkspaces(list.filter((ws) => ws.type === 'personal_instance')))
      .catch(() => message.error('加载失败'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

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
      >
        <Form form={form} layout="vertical">
          <Form.Item name="name" label={t('common.name')} rules={[{ required: true, message: t('workspace.name_placeholder') }]}>
            <Input placeholder={t('workspace.name_placeholder')} />
          </Form.Item>
          <Form.Item name="description" label={t('common.description')}>
            <Input.TextArea placeholder={t('workspace.desc_placeholder')} rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      <ShareWorkspaceModal
        open={!!shareTarget}
        workspaceId={shareTarget?.id ?? 0}
        workspaceName={shareTarget?.name || undefined}
        onClose={() => setShareTarget(null)}
      />
    </div>
  );
}
