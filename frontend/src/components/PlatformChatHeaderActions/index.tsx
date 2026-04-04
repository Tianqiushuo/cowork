/**
 * 与 CoPaw console ChatActionGroup + ChatSessionDrawer 一致：
 * 在聊天顶栏右侧提供「新建会话」「聊天记录」，会话列表从右侧抽屉打开。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Drawer, Dropdown, Flex, Popconfirm, Tooltip, Typography, message } from 'antd';
import {
  CloseOutlined,
  DeleteOutlined,
  DeploymentUnitOutlined,
  SettingOutlined,
} from '@ant-design/icons';
import { SparkHistoryLine, SparkLocalFileLine, SparkNewChatFill } from '@agentscope-ai/icons';
import {
  useChatAnywhereSessions,
  useChatAnywhereSessionsState,
} from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI';
import type { IAgentScopeRuntimeWebUISession } from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/types/ISessions';
import type { PlatformSessionApi } from '@/pages/user/Chat/sessionApi';
import { useIsMobile } from '@/hooks/useIsMobile';
import { useTranslation } from 'react-i18next';
import { workspaceModelsApi } from '@/api/modules/user/workspaceModels';
import type { ModelEntry } from '@/api/types';
import styles from './index.module.css';

type ExtendedSession = IAgentScopeRuntimeWebUISession & {
  createdAt?: string | null;
  meta?: {
    isChannelFixed?: boolean;
    channelEnabled?: boolean;
    sourceType?: string;
  };
};

function formatCreatedAt(raw: string | null | undefined): string {
  if (!raw) return '';
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function PlatformChatSessionDrawer(props: {
  open: boolean;
  onClose: () => void;
  sessionApi: PlatformSessionApi;
  fullWidth?: boolean;
}) {
  const { sessions, currentSessionId, setCurrentSessionId, setSessions } =
    useChatAnywhereSessionsState();
  const { createSession } = useChatAnywhereSessions();

  const refreshSessions = useCallback(async () => {
    const list = await props.sessionApi.getSessionList();
    setSessions(list);
  }, [props.sessionApi, setSessions]);

  useEffect(() => {
    if (props.open) void refreshSessions();
  }, [props.open, refreshSessions]);

  const handleCreateSession = useCallback(async () => {
    await createSession();
    props.onClose();
  }, [createSession, props]);

  const sortedSessions = useMemo(() => {
    return [...sessions].sort((a, b) => {
      const aIsIM = !!(a as ExtendedSession).meta?.isChannelFixed;
      const bIsIM = !!(b as ExtendedSession).meta?.isChannelFixed;
      if (aIsIM !== bIsIM) return aIsIM ? 1 : -1;
      const aTime = (a as ExtendedSession).createdAt;
      const bTime = (b as ExtendedSession).createdAt;
      if (!aTime && !bTime) return 0;
      if (!aTime) return 1;
      if (!bTime) return -1;
      return new Date(bTime).getTime() - new Date(aTime).getTime();
    });
  }, [sessions]);

  const handleSessionClick = useCallback(
    (sessionId: string) => {
      setCurrentSessionId(sessionId);
      props.onClose();
    },
    [setCurrentSessionId, props],
  );

  const handleDelete = useCallback(
    async (sessionId: string) => {
      const wasCurrent = currentSessionId === sessionId;
      try {
        const list = await props.sessionApi.removeSession({ id: sessionId });
        setSessions(list);
        if (wasCurrent) {
          setCurrentSessionId(list[0]?.id);
        }
      } catch {
        message.error('删除会话失败');
      }
    },
    [props.sessionApi, currentSessionId, setSessions, setCurrentSessionId],
  );

  return (
    <Drawer
      open={props.open}
      onClose={props.onClose}
      placement="right"
      width={props.fullWidth ? '100%' : 360}
      rootStyle={props.fullWidth ? { maxWidth: '100vw' } : undefined}
      closable={false}
      title={null}
      styles={{
        header: { display: 'none' },
        body: {
          padding: 0,
          display: 'flex',
          flexDirection: 'column',
          height: '100%',
          overflow: 'hidden',
        },
        mask: { background: 'transparent' },
      }}
      className={styles.drawer}
    >
      <div className={styles.header}>
        <span className={styles.headerTitle}>全部会话</span>
        <Button type="text" icon={<CloseOutlined />} onClick={props.onClose} aria-label="关闭" />
      </div>
      <div className={styles.createSection}>
        <Button type="primary" block className={styles.createButton} onClick={handleCreateSession}>
          新建会话
        </Button>
      </div>
      <div className={styles.listWrapper}>
        <div className={styles.list}>
          {sortedSessions.map((session) => {
            const ext = session as ExtendedSession;
            const imLocked = !!(ext.meta?.isChannelFixed && ext.meta?.channelEnabled);
            const active = session.id === currentSessionId;
            return (
              <div
                key={session.id}
                className={`${styles.item} ${active ? styles.itemActive : ''}`}
                onClick={() => handleSessionClick(session.id!)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    handleSessionClick(session.id!);
                  }
                }}
                role="button"
                tabIndex={0}
              >
                <div className={styles.itemBody}>
                  <Typography.Text ellipsis className={styles.itemName}>
                    {session.name || 'New Chat'}
                  </Typography.Text>
                  <div className={styles.metaRow}>
                    <span className={styles.time}>{formatCreatedAt(ext.createdAt ?? null)}</span>
                    {ext.meta?.sourceType && ext.meta.sourceType !== 'web' ? (
                      <span className={styles.channelTag}>{ext.meta.sourceType}</span>
                    ) : null}
                  </div>
                </div>
                {!imLocked ? (
                  <Popconfirm
                    title="确定删除该会话？"
                    okText="删除"
                    cancelText="取消"
                    onConfirm={() => void handleDelete(session.id!)}
                  >
                    <Button
                      type="text"
                      size="small"
                      danger
                      icon={<DeleteOutlined />}
                      onClick={(e) => e.stopPropagation()}
                      aria-label="删除会话"
                    />
                  </Popconfirm>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </Drawer>
  );
}

function PlatformModelIconDropdown({
  workspaceId,
  defaultModelId,
}: {
  workspaceId: number;
  defaultModelId?: number | null;
}) {
  const isMobile = useIsMobile();
  const [models, setModels] = useState<ModelEntry[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const userChangedRef = useRef(false);

  useEffect(() => {
    userChangedRef.current = false;
  }, [workspaceId]);

  useEffect(() => {
    workspaceModelsApi.available(workspaceId).then(setModels).catch(() => {});
  }, [workspaceId]);

  useEffect(() => {
    if (models.length === 0 || userChangedRef.current) return;
    const fromWs =
      defaultModelId != null && models.some((m) => m.id === defaultModelId)
        ? defaultModelId
        : null;
    const fallback =
      models.find((m) => m.is_default)?.id ?? models[0]?.id ?? null;
    setActiveId(fromWs ?? fallback);
  }, [models, defaultModelId]);

  const onPick = useCallback(
    async (id: number) => {
      userChangedRef.current = true;
      try {
        await workspaceModelsApi.switchActive(workspaceId, id);
        setActiveId(id);
        message.success('模型已切换');
      } catch {
        message.error('切换失败');
      }
    },
    [workspaceId],
  );

  if (models.length === 0) return null;

  const activeLabel =
    models.find((m) => m.id === activeId)?.display_name ?? '切换模型';

  const modelTriggerButton = (
    <Button
      type="text"
      icon={<DeploymentUnitOutlined style={{ fontSize: 18 }} />}
      aria-label={activeLabel}
    />
  );

  return (
    <Dropdown
      menu={{
        selectable: true,
        selectedKeys: activeId != null ? [String(activeId)] : [],
        items: models.map((m) => ({
          key: String(m.id),
          label: m.display_name,
        })),
        onClick: ({ key }) => void onPick(Number(key)),
      }}
      trigger={['click']}
      placement="bottomRight"
    >
      {isMobile ? (
        modelTriggerButton
      ) : (
        <Tooltip title={activeLabel} mouseEnterDelay={0.5}>
          {modelTriggerButton}
        </Tooltip>
      )}
    </Dropdown>
  );
}

export function PlatformChatHeaderActions(props: {
  sessionApi: PlatformSessionApi;
  /** 窄屏时在顶栏以图标下拉切换模型（与桌面 Select 二选一），排在文件按钮之后 */
  workspaceId?: number;
  /** 与 GET workspace 的 default_model_id 一致，用于初始高亮当前模型 */
  defaultModelId?: number | null;
  /** 提供时显示与新建/历史同风格的「文件」图标 */
  onFilesClick?: () => void;
  /** 工作区窄屏：在模型按钮右侧显示设置图标，用于展开/收起左侧导航 */
  onWorkspaceMenuToggle?: () => void;
}) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const { createSession } = useChatAnywhereSessions();
  const isMobile = useIsMobile();
  const { t } = useTranslation();

  return (
    <Flex gap={4} align="center">
      {isMobile ? (
        <Button
          type="text"
          icon={<SparkNewChatFill style={{ fontSize: 18 }} />}
          onClick={() => void createSession()}
          aria-label="新建会话"
        />
      ) : (
        <Button
          type="text"
          size="small"
          icon={<SparkNewChatFill style={{ fontSize: 18 }} />}
          onClick={() => void createSession()}
          aria-label="新建会话"
          style={{ whiteSpace: 'nowrap' }}
        >
          新建会话
        </Button>
      )}
      {isMobile ? (
        <Button
          type="text"
          icon={<SparkHistoryLine style={{ fontSize: 18 }} />}
          onClick={() => setDrawerOpen(true)}
          aria-label="聊天记录"
        />
      ) : (
        <Button
          type="text"
          size="small"
          icon={<SparkHistoryLine style={{ fontSize: 18 }} />}
          onClick={() => setDrawerOpen(true)}
          aria-label="聊天记录"
          style={{ whiteSpace: 'nowrap' }}
        >
          聊天记录
        </Button>
      )}
      {props.onFilesClick
        ? isMobile ? (
            <Button
              type="text"
              icon={<SparkLocalFileLine style={{ fontSize: 18 }} />}
              onClick={props.onFilesClick}
              aria-label="会话文件"
            />
          ) : (
            <Button
              type="text"
              size="small"
              icon={<SparkLocalFileLine style={{ fontSize: 18 }} />}
              onClick={props.onFilesClick}
              aria-label="会话文件"
              style={{ whiteSpace: 'nowrap' }}
            >
              会话文件
            </Button>
          )
        : null}
      {isMobile && props.workspaceId != null ? (
        <PlatformModelIconDropdown
          workspaceId={props.workspaceId}
          defaultModelId={props.defaultModelId}
        />
      ) : null}
      {isMobile && props.onWorkspaceMenuToggle ? (
        <Button
          type="text"
          icon={<SettingOutlined style={{ fontSize: 18 }} />}
          onClick={props.onWorkspaceMenuToggle}
          aria-label={t('workspace.open_menu')}
        />
      ) : null}
      <PlatformChatSessionDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        sessionApi={props.sessionApi}
        fullWidth={isMobile}
      />
    </Flex>
  );
}
