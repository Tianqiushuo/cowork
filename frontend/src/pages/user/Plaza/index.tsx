import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Button, Typography, Tag, Empty, Spin, message } from 'antd';
import { RobotOutlined, StarOutlined, StarFilled } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import i18n from '@/i18n';
import { plazaApi } from '@/api/modules/user/plaza';
import { sysDictApi, type SysDictItem } from '@/api/modules/user/sysDict';
import { workspacesApi } from '@/api/modules/user/workspaces';
import type { Template, Workspace } from '@/api/types';
import styles from './index.module.css';

const DICT_TYPE_APP_LAYER = 'AI智能体应用分层';
type PlazaInitData = {
  tplRes: { items: Template[] };
  dictItems: SysDictItem[];
  workspaces: Workspace[];
};
let plazaInitPromise: Promise<PlazaInitData> | null = null;

function loadPlazaInitData(): Promise<PlazaInitData> {
  if (!plazaInitPromise) {
    plazaInitPromise = Promise.all([
      plazaApi.listTemplates(),
      sysDictApi.listByTypeName(DICT_TYPE_APP_LAYER),
      workspacesApi.list(),
    ])
      .then(([tplRes, dictItems, workspaces]) => ({ tplRes, dictItems, workspaces }))
      .catch((err) => {
        plazaInitPromise = null;
        throw err;
      });
  }
  return plazaInitPromise;
}

export default function PlazaPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<Template[]>([]);
  const [layerTabs, setLayerTabs] = useState<SysDictItem[]>([]);
  const [activeLayer, setActiveLayer] = useState<string>('all');
  const [loading, setLoading] = useState(true);
  const [startingId, setStartingId] = useState<number | null>(null);
  const [collectingId, setCollectingId] = useState<number | null>(null);
  const [collectedIds, setCollectedIds] = useState<Set<number>>(new Set());

  useEffect(() => {
    loadPlazaInitData()
      .then(({ tplRes, dictItems, workspaces }) => {
        setTemplates(tplRes.items);
        setLayerTabs(dictItems);
        const ids = new Set<number>();
        workspaces.forEach((ws: Workspace) => {
          if (ws.type === 'personal_instance' && ws.source_template_id) {
            ids.add(ws.source_template_id);
          }
        });
        setCollectedIds(ids);
      })
      .catch(() => message.error(i18n.t('plaza.load_fail')))
      .finally(() => setLoading(false));
  }, []);

  const handleStartChat = async (templateId: number) => {
    setStartingId(templateId);
    try {
      const result = await workspacesApi.useTemplate(templateId);
      navigate(`/user/chat/${result.workspace_id}`);
    } catch {
      message.error(t('plaza.create_workspace_fail'));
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

  const filteredTemplates = templates.filter((tpl) => {
    if (activeLayer === 'all') return true;
    const cat = (tpl.category || '').trim();
    const hitByValue = cat === activeLayer;
    const hitByName = layerTabs.some(
      (item) => item.value === activeLayer && item.name && item.name.trim() === cat,
    );
    return hitByValue || hitByName;
  });

  if (loading) {
    return (
      <div className={styles.loading}>
        <Spin size="large" />
      </div>
    );
  }

  return (
    <div className={styles.plaza}>
      <Typography.Title level={3} className={styles.title}>
        {t('plaza.title')}
      </Typography.Title>
      <div className={styles.tabsWrap}>
        <Button
          className={`${styles.tabBtn} ${activeLayer === 'all' ? styles.tabBtnActive : ''}`}
          type={activeLayer === 'all' ? 'primary' : 'default'}
          onClick={() => setActiveLayer('all')}
        >
          {t('plaza.all', '全部')}
        </Button>
        {layerTabs.map((item) => {
          const value = (item.value || '').trim();
          if (!value) return null;
          const label = (item.name || value).trim();
          return (
            <Button
              key={value}
              className={`${styles.tabBtn} ${activeLayer === value ? styles.tabBtnActive : ''}`}
              type={activeLayer === value ? 'primary' : 'default'}
              onClick={() => setActiveLayer(value)}
            >
              {label}
            </Button>
          );
        })}
      </div>
      {filteredTemplates.length === 0 ? (
        <Empty description={t('plaza.empty')} />
      ) : (
        <Row gutter={{ xs: 12, sm: 16, md: 16, lg: 16 }} className={styles.grid}>
          {filteredTemplates.map((tpl) => {
            const isCollected = collectedIds.has(tpl.id);
            return (
              <Col xs={24} sm={12} md={8} lg={6} xl={6} key={tpl.id}>
                <Card
                  className={styles.card}
                  hoverable
                  actions={[
                    <Button
                      type="primary"
                      key="start"
                      block
                      loading={startingId === tpl.id}
                      onClick={() => handleStartChat(tpl.id)}
                    >
                      {t('plaza.start_chat')}
                    </Button>,
                    isCollected ? (
                      <Button
                        key="collected"
                        type="text"
                        block
                        icon={<StarFilled className={styles.starCollected} />}
                        disabled
                      >
                        {t('plaza.collected')}
                      </Button>
                    ) : (
                      <Button
                        key="collect"
                        type="text"
                        block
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
                    avatar={<RobotOutlined className={styles.avatarIcon} />}
                    title={tpl.name}
                    description={
                      <>
                        <Typography.Paragraph ellipsis={{ rows: 2 }} style={{ marginBottom: 8 }}>
                          {tpl.description || t('plaza.no_description')}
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
