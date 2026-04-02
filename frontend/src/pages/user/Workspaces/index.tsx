import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Tag, Typography, Empty, Spin, Button, Modal, Form, Input, Select, InputNumber, message, Popconfirm, Grid } from 'antd';
import { PlusOutlined, MessageOutlined, SettingOutlined, ShareAltOutlined, DeleteOutlined, RobotOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { workspacesApi } from '@/api/modules/user/workspaces';
import ShareWorkspaceModal from '@/components/ShareWorkspaceModal';
import ImageUpload from '@/components/ImageUpload';
import shareFormStyles from '@/components/ShareWorkspaceModal/index.module.css';
import type { Workspace } from '@/api/types';
import { sysDictApi, type SysDictItem } from '@/api/modules/user/sysDict';
import { userHrmSysDeptApi, type HrmSysDeptOrgNode } from '@/api/modules/user/hrmSysDept';
import styles from './index.module.css';

const APP_LAYER_DICT_TYPE = 'AI智能体应用分层';
const APP_TAG_DICT_TYPE = 'AI智能体应用标签';
const HEADER_GRADIENTS = [
  'linear-gradient(to bottom right, #08AEEA, #2AF598)',
  'linear-gradient(to bottom right, #6366F1, #8B5CF6, #A78BFA)',
  'linear-gradient(to bottom right, #F97316, #FB923C, #FBBF24)',
  'linear-gradient(to bottom right, #EC4899, #F472B6, #A78BFA)',
  'linear-gradient(to bottom right, #0EA5E9, #38BDF8, #7DD3FC)',
  'linear-gradient(to bottom right, #10B981, #34D399, #6EE7B7)',
];

/** 用户新建个人 Agent 时表单默认应用图标（可再上传替换） */
const DEFAULT_USER_AGENT_APP_ICON_URL =
  'https://prm.epass.sundray.com/static/sundray-portal/clue/20260401/defAiImg_20260401155631.png';

export default function WorkspacesPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [form] = Form.useForm();
  const [shareTarget, setShareTarget] = useState<Workspace | null>(null);
  const [categoryOptions, setCategoryOptions] = useState<SysDictItem[]>([]);
  const [categoryLoading, setCategoryLoading] = useState(false);
  const [tagOptions, setTagOptions] = useState<SysDictItem[]>([]);
  const [tagLoading, setTagLoading] = useState(false);
  const [deptOrgTree, setDeptOrgTree] = useState<HrmSysDeptOrgNode[]>([]);
  const [deptLoading, setDeptLoading] = useState(false);

  const screens = Grid.useBreakpoint();
  /** 与 UserLayout 一致：md 未就绪时先按桌面，避免首屏误判 */
  const isMobile = screens.md === false;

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
    setCategoryLoading(true);
    setTagLoading(true);
    setDeptLoading(true);

    const workspacesPromise = workspacesApi
      .list()
      .then((list) => {
        if (!cancelled) {
          setWorkspaces(list.filter((ws) => ws.type === 'personal_instance'));
        }
      })
      .catch(() => {
        if (!cancelled) message.error('加载失败');
      });

    const categoryPromise = sysDictApi
      .listByTypeName(APP_LAYER_DICT_TYPE)
      .then((rows) => {
        if (!cancelled) setCategoryOptions(rows);
      })
      .catch(() => {
        if (!cancelled) {
          setCategoryOptions([]);
          message.error('应用分类字典加载失败');
        }
      })
      .finally(() => {
        if (!cancelled) setCategoryLoading(false);
      });

    const deptPromise = userHrmSysDeptApi
      .getOrgTree()
      .then((rows) => {
        if (!cancelled) setDeptOrgTree(rows);
      })
      .catch(() => {
        if (!cancelled) {
          setDeptOrgTree([]);
          message.error('部门树加载失败');
        }
      })
      .finally(() => {
        if (!cancelled) setDeptLoading(false);
      });

    const tagPromise = sysDictApi
      .listByTypeName(APP_TAG_DICT_TYPE)
      .then((rows) => {
        if (!cancelled) setTagOptions(rows);
      })
      .catch(() => {
        if (!cancelled) {
          setTagOptions([]);
          message.error('应用标签字典加载失败');
        }
      })
      .finally(() => {
        if (!cancelled) setTagLoading(false);
      });

    Promise.allSettled([workspacesPromise, categoryPromise, deptPromise, tagPromise]).finally(() => {
      if (!cancelled) setLoading(false);
    });

    return () => {
      cancelled = true;
    };
  }, []);

  const createFormLayout = isMobile
    ? {}
    : ({
        labelCol: { flex: '0 0 6em' },
        wrapperCol: { flex: 1 },
      } as const);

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
      paddingTop: isMobile ? 16 : 32,
      paddingRight: isMobile ? 16 : 32,
      paddingLeft: isMobile ? 16 : undefined,
    },
  };

  useEffect(() => {
    if (modalOpen) {
      const firstTagValue = tagOptions
        .map((item) => (item.value || '').trim())
        .find((v) => !!v);
      form.setFieldsValue({
        display_tags: firstTagValue ? [firstTagValue] : [],
        display_icon_url: DEFAULT_USER_AGENT_APP_ICON_URL,
      });
    }
  }, [modalOpen, tagOptions, form]);

  const handleCreate = async () => {
    try {
      const values = await form.validateFields();
      setCreating(true);
      await workspacesApi.createWorkspace(values);
      message.success(t('workspace.create_success'));
      setModalOpen(false);
      form.resetFields();
      load();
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

  const resolveCategoryName = (value?: string) => {
    const v = (value || '').trim();
    if (!v) return '';
    const hit = categoryOptions.find((x) => (x.value || '').trim() === v);
    return (hit?.name || v).trim();
  };

  const resolveTagNames = (values?: string[]) => {
    if (!Array.isArray(values)) return [];
    return values
      .map((raw) => {
        const v = String(raw || '').trim();
        if (!v) return '';
        const hit = tagOptions.find((x) => (x.value || '').trim() === v);
        return ((hit?.name || v) || '').trim();
      })
      .filter(Boolean);
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <div>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 12,
          marginBottom: 10,
        }}
      >
        <Typography.Title level={3} className="dc-page-title" style={{ margin: 0 }}>
          {t('workspace.title')}
        </Typography.Title>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)}>
          {t('workspace.create')}
        </Button>
      </div>

      {workspaces.length === 0 ? (
        <Empty description={t('workspace.empty')} />
      ) : (
        <Row gutter={[16, 16]}>
          {workspaces.map((ws) => (
            <Col xs={24} sm={12} md={12} lg={12} xl={6} key={ws.id}>
              <Card
                className={styles.card}
                hoverable
                onClick={() => navigate(`/user/workspaces/${ws.id}/chat`)}
              >
                <div className={styles.headerShell}>
                  <div className={styles.header} style={{ background: HEADER_GRADIENTS[ws.id % HEADER_GRADIENTS.length] }}>
                    <div className={styles.headerLeft}>
                      <div className={styles.headerTitle}>{ws.name || `Agent #${ws.id}`}</div>
                      <div className={styles.headerTags}>
                        {(() => {
                          const cfg = ws.instance_config;
                          const category = resolveCategoryName(cfg?.display_category);
                          const tags = resolveTagNames(cfg?.display_tags);
                          return (
                            <>
                              {category && <span className={styles.headerPill}>{category}</span>}
                              {tags.map((tag) => (
                                <span key={`${ws.id}-tag-${tag}`} className={styles.headerPill}>
                                  {tag}
                                </span>
                              ))}
                            </>
                          );
                        })()}
                      </div>
                    </div>
                    <div className={styles.headerIconWrap}>
                      {ws.instance_config?.display_icon_url ? (
                        <img
                          src={ws.instance_config.display_icon_url}
                          alt={ws.name || 'agent'}
                          className={styles.headerIcon}
                        />
                      ) : (
                        <RobotOutlined className={styles.avatarIcon} />
                      )}
                    </div>
                  </div>
                </div>

                <div className={styles.content}>
                  <h3 className={styles.contentTitle}>{ws.name || `Agent #${ws.id}`}</h3>
                  <p className={styles.desc}>{ws.description || '暂无描述'}</p>
                  <Typography.Text type="secondary" className={styles.dateText}>
                    {new Date(ws.created_at).toLocaleDateString()}
                  </Typography.Text>
                </div>

                <div className={styles.footer}>
                  <Button
                    className={styles.actionBtn}
                    type="text"
                    icon={<MessageOutlined />}
                    onClick={(e) => { e.stopPropagation(); navigate(`/user/workspaces/${ws.id}/chat`); }}
                  >
                    {t('workspace.enter_chat')}
                  </Button>
                  <Button
                    className={styles.actionBtn}
                    type="text"
                    icon={<SettingOutlined />}
                    onClick={(e) => { e.stopPropagation(); navigate(`/user/workspaces/${ws.id}/config`); }}
                  >
                    {t('workspace.configure')}
                  </Button>
                  <Button
                    className={styles.actionBtn}
                    type="text"
                    icon={<ShareAltOutlined />}
                    onClick={(e) => { e.stopPropagation(); setShareTarget(ws); }}
                  >
                    {t('workspace.share_to_plaza')}
                  </Button>
                  <Popconfirm
                    title="确定删除该工作区？"
                    onConfirm={() => handleDelete(ws.id)}
                    onPopupClick={(e) => e.stopPropagation()}
                  >
                    <Button
                      className={`${styles.actionBtn} ${styles.deleteBtn}`}
                      type="text"
                      icon={<DeleteOutlined />}
                      onClick={(e) => e.stopPropagation()}
                    >
                      {t('common.delete')}
                    </Button>
                  </Popconfirm>
                </div>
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
        width={isMobile ? 'calc(100vw - 32px)' : 720}
        centered
        styles={createModalStyles}
      >
        <Form
          className={isMobile ? undefined : shareFormStyles.formDesktop}
          form={form}
          layout={isMobile ? 'vertical' : 'horizontal'}
          labelAlign={isMobile ? 'left' : 'right'}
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

          <Form.Item name="display_category" label="应用分类" rules={[{ required: true, message: '请选择应用分类' }]}>
            <Select placeholder="请选择应用分类" allowClear={false} loading={categoryLoading}>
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

          <Form.Item name="display_tags" label="应用标签" rules={[{ required: true, message: '请选择应用标签' }]}>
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

          <Form.Item name="display_icon_url" label="应用图标" rules={[{ required: true, message: '请上传应用图标' }]}>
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
                  {fields.map((field) => {
                    const { key, ...restField } = field;
                    return (
                    <div
                      key={key}
                      className={isMobile ? shareFormStyles.exampleRowMobile : undefined}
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
                        className={isMobile ? shareFormStyles.exampleRowMobileDelete : undefined}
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
        </Form>
      </Modal>

      <ShareWorkspaceModal
        open={!!shareTarget}
        workspace={shareTarget}
        onClose={() => setShareTarget(null)}
        categoryOptions={categoryOptions}
        categoryLoading={categoryLoading}
        tagOptions={tagOptions}
        tagLoading={tagLoading}
        deptOrgTree={deptOrgTree}
        deptLoading={deptLoading}
      />
    </div>
  );
}
