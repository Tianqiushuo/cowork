import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Button, Typography, Tag, Empty, Spin, message } from 'antd';
import { RobotOutlined, StarOutlined, StarFilled } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { plazaApi } from '@/api/modules/user/plaza';
import { workspacesApi } from '@/api/modules/user/workspaces';
import type { Template, Workspace } from '@/api/types';

export default function PlazaPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<Template[]>([]);
  const [loading, setLoading] = useState(true);
  const [startingId, setStartingId] = useState<number | null>(null);
  const [collectingId, setCollectingId] = useState<number | null>(null);
  const [collectedIds, setCollectedIds] = useState<Set<number>>(new Set());

  useEffect(() => {
    Promise.all([
      plazaApi.listTemplates(),
      workspacesApi.list(),
    ]).then(([tplRes, workspaces]) => {
      setTemplates(tplRes.items);
      const ids = new Set<number>();
      workspaces.forEach((ws: Workspace) => {
        if (ws.type === 'personal_instance' && ws.source_template_id) {
          ids.add(ws.source_template_id);
        }
      });
      setCollectedIds(ids);
    }).catch(() => message.error('加载失败'))
      .finally(() => setLoading(false));
  }, []);

  const handleStartChat = async (templateId: number) => {
    setStartingId(templateId);
    try {
      const result = await workspacesApi.useTemplate(templateId);
      navigate(`/user/chat/${result.workspace_id}`);
    } catch {
      message.error('创建工作区失败');
    } finally {
      setStartingId(null);
    }
  };

  const handleCollect = async (templateId: number) => {
    setCollectingId(templateId);
    try {
      await workspacesApi.collectTemplate(templateId);
      setCollectedIds((prev) => new Set(prev).add(templateId));
      message.success(t('plaza.collect_success'));
    } catch {
      message.error(t('plaza.collect_fail'));
    } finally {
      setCollectingId(null);
    }
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <div>
      <Typography.Title level={3}>{t('plaza.title')}</Typography.Title>
      {templates.length === 0 ? (
        <Empty description={t('plaza.empty')} />
      ) : (
        <Row gutter={[16, 16]}>
          {templates.map((tpl) => {
            const isCollected = collectedIds.has(tpl.id);
            return (
              <Col xs={24} sm={12} md={8} lg={6} key={tpl.id}>
                <Card
                  hoverable
                  actions={[
                    <Button
                      type="primary"
                      key="start"
                      loading={startingId === tpl.id}
                      onClick={() => handleStartChat(tpl.id)}
                    >
                      {t('plaza.start_chat')}
                    </Button>,
                    isCollected ? (
                      <Button key="collected" type="text" icon={<StarFilled style={{ color: '#faad14' }} />} disabled>
                        {t('plaza.collected')}
                      </Button>
                    ) : (
                      <Button
                        key="collect"
                        type="text"
                        icon={<StarOutlined />}
                        loading={collectingId === tpl.id}
                        onClick={() => handleCollect(tpl.id)}
                      >
                        {t('plaza.collect')}
                      </Button>
                    ),
                  ]}
                >
                  <Card.Meta
                    avatar={<RobotOutlined style={{ fontSize: 32, color: '#1677ff' }} />}
                    title={tpl.name}
                    description={
                      <>
                        <Typography.Paragraph ellipsis={{ rows: 2 }} style={{ marginBottom: 8 }}>
                          {tpl.description || '暂无描述'}
                        </Typography.Paragraph>
                        {tpl.category && <Tag>{tpl.category}</Tag>}
                      </>
                    }
                  />
                </Card>
              </Col>
            );
          })}
        </Row>
      )}
    </div>
  );
}
