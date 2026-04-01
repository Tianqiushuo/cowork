import { useState, useEffect, useRef, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Button, Typography, Empty, Spin, message, Input } from 'antd';
import { RobotOutlined, StarOutlined, StarFilled, UserOutlined, ThunderboltOutlined, SearchOutlined, LeftOutlined, RightOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import i18n from '@/i18n';
import { plazaApi } from '@/api/modules/user/plaza';
import { sysDictApi, type SysDictItem } from '@/api/modules/user/sysDict';
import { workspacesApi } from '@/api/modules/user/workspaces';
import type { Template, Workspace } from '@/api/types';
import styles from './index.module.css';

const DICT_TYPE_APP_LAYER = 'AI智能体应用分层';
type PlazaInitData = {
  templates: Template[];
  dictItems: SysDictItem[];
  workspaces: Workspace[];
};
const HEADER_GRADIENTS = [
  'linear-gradient(to bottom right, #08AEEA, #2AF598)',
  'linear-gradient(to bottom right, #6366F1, #8B5CF6, #A78BFA)',
  'linear-gradient(to bottom right, #F97316, #FB923C, #FBBF24)',
  'linear-gradient(to bottom right, #EC4899, #F472B6, #A78BFA)',
  'linear-gradient(to bottom right, #0EA5E9, #38BDF8, #7DD3FC)',
  'linear-gradient(to bottom right, #10B981, #34D399, #6EE7B7)',
];

/** 每次进入广场重新拉取（GET 在 request 层合并并发相同请求，避免 StrictMode 双请求） */
function loadPlazaInitData(): Promise<PlazaInitData> {
  return Promise.all([
    plazaApi.listTemplatesAll(),
    sysDictApi.listByTypeName(DICT_TYPE_APP_LAYER),
    workspacesApi.list(),
  ]).then(([templates, dictItems, workspaces]) => ({ templates, dictItems, workspaces }));
}

export default function PlazaPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<Template[]>([]);
  const [layerTabs, setLayerTabs] = useState<SysDictItem[]>([]);
  const [activeLayer, setActiveLayer] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [isStuck, setIsStuck] = useState(false);
  const [collectingId, setCollectingId] = useState<number | null>(null);
  const [collectedIds, setCollectedIds] = useState<Set<number>>(new Set());
  const [templateWorkspaceMap, setTemplateWorkspaceMap] = useState<Map<number, number>>(new Map());
  const stickyRef = useRef<HTMLDivElement>(null);
  const tabsScrollRef = useRef<HTMLDivElement>(null);
  const [canScrollLeft, setCanScrollLeft] = useState(false);
  const [canScrollRight, setCanScrollRight] = useState(false);

  useEffect(() => {
    let cancelled = false;
    loadPlazaInitData()
      .then(({ templates, dictItems, workspaces }) => {
        if (cancelled) return;
        setTemplates(templates);
        setLayerTabs(dictItems);
        const ids = new Set<number>();
        const wsMap = new Map<number, number>();
        templates.forEach((tpl) => {
          if (tpl.is_collected) {
            ids.add(tpl.id);
            if (tpl.collected_workspace_id) wsMap.set(tpl.id, tpl.collected_workspace_id);
          }
        });
        workspaces.forEach((ws: Workspace) => {
          if (ws.type === 'personal_instance' && ws.source_template_id) {
            ids.add(ws.source_template_id);
            wsMap.set(ws.source_template_id, ws.id);
          }
        });
        setCollectedIds(ids);
        setTemplateWorkspaceMap(wsMap);
      })
      .catch(() => {
        if (!cancelled) message.error(i18n.t('plaza.load_fail'));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const checkTabsScroll = useCallback(() => {
    const el = tabsScrollRef.current;
    if (!el) return;
    setCanScrollLeft(el.scrollLeft > 1);
    setCanScrollRight(el.scrollLeft + el.clientWidth < el.scrollWidth - 1);
  }, []);

  const scrollTabs = useCallback((dir: 'left' | 'right') => {
    const el = tabsScrollRef.current;
    if (!el) return;
    const step = Math.max(180, Math.floor(el.clientWidth * 0.75));
    const delta = dir === 'right' ? step : -step;
    el.scrollTo({ left: el.scrollLeft + delta, behavior: 'smooth' });
  }, []);

  useEffect(() => {
    const el = tabsScrollRef.current;
    if (!el) return;
    checkTabsScroll();
    el.addEventListener('scroll', checkTabsScroll, { passive: true });
    const ro = new ResizeObserver(checkTabsScroll);
    ro.observe(el);
    return () => {
      el.removeEventListener('scroll', checkTabsScroll);
      ro.disconnect();
    };
  }, [checkTabsScroll, layerTabs, activeLayer, searchQuery]);

  useEffect(() => {
    const el = stickyRef.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      ([entry]) => setIsStuck(!entry.isIntersecting),
      // Header 高度约 64px，提前进入吸顶态，避免视觉“无渐变”
      { threshold: 0, rootMargin: '-65px 0px 0px 0px' },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const handleCollect = async (templateId: number) => {
    setCollectingId(templateId);
    try {
      const result = await workspacesApi.collectTemplate(templateId);
      setCollectedIds((prev) => new Set(prev).add(templateId));
      setTemplateWorkspaceMap((prev) => {
        const next = new Map(prev);
        next.set(templateId, result.workspace_id);
        return next;
      });
      message.success(t('plaza.collect_success'));
    } catch {
      message.error(t('plaza.collect_fail'));
    } finally {
      setCollectingId(null);
    }
  };

  const handleUncollect = async (templateId: number) => {
    const workspaceId = templateWorkspaceMap.get(templateId);
    if (!workspaceId) {
      message.error(t('plaza.uncollect_fail', '取消收藏失败'));
      return;
    }
    setCollectingId(templateId);
    try {
      await workspacesApi.deleteWorkspace(workspaceId);
      setCollectedIds((prev) => {
        const next = new Set(prev);
        next.delete(templateId);
        return next;
      });
      setTemplateWorkspaceMap((prev) => {
        const next = new Map(prev);
        next.delete(templateId);
        return next;
      });
      message.success(t('plaza.uncollect_success', '已取消收藏'));
    } catch {
      message.error(t('plaza.uncollect_fail', '取消收藏失败'));
    } finally {
      setCollectingId(null);
    }
  };

  const normalizeTags = (tags: unknown): string[] => {
    if (Array.isArray(tags)) return tags.filter((x): x is string => typeof x === 'string' && !!x.trim());
    if (typeof tags === 'string') {
      const raw = tags.trim();
      if (!raw) return [];
      if (raw.startsWith('[') && raw.endsWith(']')) {
        try {
          const parsed = JSON.parse(raw);
          if (Array.isArray(parsed)) {
            return parsed
              .filter((x): x is string => typeof x === 'string')
              .map((s) => s.trim())
              .filter(Boolean);
          }
        } catch {
          // ignore JSON parse error and fallback to CSV parsing
        }
      }
      return raw.split(',').map((s) => s.trim()).filter(Boolean);
    }
    return [];
  };

  const resolveTemplateTags = (tpl: Template): string[] =>
    normalizeTags(tpl.display_tags_name ?? tpl.display_tags);

  const bumpEnterClick = async (templateId: number) => {
    try {
      const { enter_click_count, users_count } = await plazaApi.recordTemplateEnterClick(templateId);
      setTemplates((prev) =>
        prev.map((x) =>
          x.id === templateId ? { ...x, enter_click_count, users_count } : x,
        ),
      );
    } catch (e) {
      console.warn('plaza enter-click 统计上报失败', e);
    }
  };

  const handleStartChat = async (templateId: number) => {
    try {
      const result = await workspacesApi.useTemplate(templateId);
      await bumpEnterClick(templateId);
      navigate(`/user/chat/${result.workspace_id}`);
    } catch {
      message.error(t('plaza.create_workspace_fail'));
    }
  };

  const openAppLink = (rawLink: string) => {
    const link = rawLink.trim();
    if (!link) return false;
    const isExternal = /^https?:\/\//i.test(link);
    if (isExternal) {
      window.open(link, '_blank', 'noopener,noreferrer');
      return true;
    }
    navigate(link.startsWith('/') ? link : `/${link}`);
    return true;
  };

  const handleCardClick = async (tpl: Template) => {
    if (tpl.display_link) {
      const opened = openAppLink(tpl.display_link);
      if (opened) {
        await bumpEnterClick(tpl.id);
        return;
      }
    }
    await handleStartChat(tpl.id);
  };

  const filteredTemplates = templates.filter((tpl) => {
    const q = searchQuery.trim().toLowerCase();
    if (q) {
      const tags = resolveTemplateTags(tpl).join(' ').toLowerCase();
      const hit = [
        tpl.name || '',
        tpl.description || '',
        tpl.display_category || '',
        tpl.display_category_name || '',
        tags,
      ].some((s) => s.toLowerCase().includes(q));
      if (!hit) return false;
    }
    if (activeLayer === 'all') return true;
    const cat = (tpl.display_category || '').trim();
    const hitByValue = cat === activeLayer;
    const hitByName = layerTabs.some(
      (item) => item.value === activeLayer && item.name && item.name.trim() === cat,
    );
    return hitByValue || hitByName;
  });

  const resolveCategoryLabel = (rawCategory: string): string => {
    const normalized = rawCategory.trim();
    if (!normalized) return '智能体';
    const hit = layerTabs.find((item) => (item.value || '').trim() === normalized);
    if (hit?.name?.trim()) return hit.name.trim();
    return normalized;
  };

  const groupedTemplates = (() => {
    if (activeLayer !== 'all') {
      return [{
        key: activeLayer,
        label: resolveCategoryLabel(activeLayer),
        items: filteredTemplates,
      }];
    }

    const map = new Map<string, Template[]>();
    filteredTemplates.forEach((tpl) => {
      const key = (tpl.display_category || '').trim() || '__uncategorized';
      const current = map.get(key) || [];
      current.push(tpl);
      map.set(key, current);
    });

    const groups: Array<{ key: string; label: string; items: Template[] }> = [];
    layerTabs.forEach((item) => {
      const value = (item.value || '').trim();
      if (!value) return;
      const items = map.get(value);
      if (!items || items.length === 0) return;
      groups.push({
        key: value,
        label: (item.name || value).trim(),
        items,
      });
      map.delete(value);
    });

    if (map.has('__uncategorized')) {
      groups.push({
        key: '__uncategorized',
        label: '其他',
        items: map.get('__uncategorized') || [],
      });
      map.delete('__uncategorized');
    }

    map.forEach((items, key) => {
      groups.push({
        key,
        label: resolveCategoryLabel(key),
        items,
      });
    });

    return groups;
  })();

  if (loading) {
    return (
      <div className={styles.loading}>
        <Spin size="large" />
      </div>
    );
  }

  return (
    <div className={styles.plaza}>
      <div ref={stickyRef} className={styles.stickySentinel} />
      <div className={`${styles.stickyTop} ${isStuck ? styles.stickyTopStuck : ''}`}>
        <Typography.Title level={3} className={styles.title}>
          {t('plaza.title')}
        </Typography.Title>
        <div className={styles.tabsBar}>
          <Button
            className={`${styles.tabBtn} ${activeLayer === 'all' ? styles.tabBtnActive : ''}`}
            type={activeLayer === 'all' ? 'primary' : 'default'}
            onClick={() => setActiveLayer('all')}
          >
            {t('plaza.all', '全部')}
          </Button>
          {canScrollLeft && (
            <Button
              type="text"
              shape="circle"
              className={styles.scrollBtn}
              icon={<LeftOutlined />}
              onClick={() => scrollTabs('left')}
            />
          )}
          <div ref={tabsScrollRef} className={styles.tabsWrap}>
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
          {canScrollRight && (
            <Button
              type="text"
              shape="circle"
              className={styles.scrollBtn}
              icon={<RightOutlined />}
              onClick={() => scrollTabs('right')}
            />
          )}
          <div className={styles.searchWrap}>
            <Input
              allowClear
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="搜索智能体"
              prefix={<SearchOutlined />}
            />
          </div>
        </div>
      </div>
      {filteredTemplates.length === 0 ? (
        <Empty description={t('plaza.empty')} />
      ) : (
        <div className={styles.sections}>
          {groupedTemplates.map((group) => (
            <section key={group.key} className={styles.section}>
              <div className={styles.sectionHead}>
                <div className={styles.sectionMark} />
                <h2 className={styles.sectionTitle}>{group.label}</h2>
              </div>
              <Row gutter={{ xs: 12, sm: 16, md: 16, lg: 16 }} className={styles.grid}>
                {group.items.map((tpl) => {
                  const isCollected = collectedIds.has(tpl.id);
                  const tags = resolveTemplateTags(tpl);
                  const categoryValue = (tpl.display_category || '智能体').trim();
                  const category =
                    (tpl.display_category_name && tpl.display_category_name.trim()) ||
                    resolveCategoryLabel(categoryValue);
                  const gradient = HEADER_GRADIENTS[tpl.id % HEADER_GRADIENTS.length];
                  const enterClickCount = Number(tpl.enter_click_count ?? 0);
                  const usersCount = Number(tpl.users_count ?? 0);
                  return (
                    <Col xs={24} sm={12} md={8} lg={6} xl={6} key={tpl.id}>
                      <Card
                        className={styles.card}
                        hoverable
                        onClick={() => void handleCardClick(tpl)}
                      >
                        <div className={styles.headerShell}>
                          <div className={styles.header} style={{ background: gradient }}>
                            <div className={styles.headerLeft}>
                              <div className={styles.headerTitle}>{tpl.name || '未命名应用'}</div>
                              <div className={styles.headerTags}>
                                <span className={styles.headerPill}>{category}</span>
                                {tags.map((tag) => (
                                  <span key={`${tpl.id}-head-${tag}`} className={styles.headerPill}>
                                    {tag}
                                  </span>
                                ))}
                              </div>
                            </div>
                            <div className={styles.headerIconWrap}>
                              {tpl.display_icon_url ? (
                                <img src={tpl.display_icon_url} alt={tpl.name || 'app'} className={styles.headerIcon} />
                              ) : (
                                <RobotOutlined className={styles.avatarIcon} />
                              )}
                            </div>
                          </div>
                        </div>
                        <div className={styles.content}>
                          <h3 className={styles.contentTitle}>{tpl.name || '未命名应用'}</h3>
                          <p className={styles.desc}>{tpl.description || t('plaza.no_description')}</p>
                        </div>
                        <div className={styles.footer}>
                          <div className={styles.footerStats}>
                            <span className={styles.statItem}>
                              <UserOutlined className={styles.statIcon} />
                              <span className={styles.statText}>
                                {t('plaza.users_count_label', { count: usersCount })}
                              </span>
                            </span>
                            <span className={styles.statItem}>
                              <ThunderboltOutlined className={styles.statIcon} />
                              <span className={styles.statText}>
                                {t('plaza.enter_click_label', { count: enterClickCount })}
                              </span>
                            </span>
                          </div>
                          <div className={styles.footerCollect}>
                            {isCollected ? (
                              <Button
                                size="small"
                                type="text"
                                icon={<StarFilled className={styles.starCollected} />}
                                loading={collectingId === tpl.id}
                                className={styles.collectBtn}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void handleUncollect(tpl.id);
                                }}
                              >
                                {t('plaza.collected')}
                              </Button>
                            ) : (
                              <Button
                                size="small"
                                type="text"
                                icon={<StarOutlined className={styles.collectIcon} />}
                                loading={collectingId === tpl.id}
                                className={styles.collectBtn}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void handleCollect(tpl.id);
                                }}
                              >
                                {t('plaza.collect')}
                              </Button>
                            )}
                          </div>
                        </div>
                      </Card>
                    </Col>
                  );
                })}
              </Row>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
