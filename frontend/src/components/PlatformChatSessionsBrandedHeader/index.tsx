import { useContext } from 'react';
import { Link } from 'react-router-dom';
import { IconButton } from '@agentscope-ai/design';
import { SparkOperateLeftLine, SparkOperateRightLine } from '@agentscope-ai/icons';
import { useProviderContext } from '@agentscope-ai/chat';
import { useChatAnywhereOptions } from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/Context/ChatAnywhereOptionsContext';
import { ChatAnyWhereLayoutContext } from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/Context/ChatAnywhereLayoutContext';
import { ROUTES } from '@/router/constants';
import { USER_PLATFORM_LOGO_URL } from '@/constants/userBranding';

/**
 * 聊天会话列表顶栏：品牌 Logo + 标题可点进用户首页（广场），行为对齐 UserLayout。
 * 需在 AgentScopeRuntimeWebUI 内渲染，以使用库内 layout / options context。
 */
export function PlatformChatSessionsBrandedHeader(props: { title: string }) {
  const { getPrefixCls } = useProviderContext();
  const prefixCls = getPrefixCls('chat-anywhere-sessions');
  const multiple = useChatAnywhereOptions((v) => v.session.multiple);
  const { toggleCollapsed, collapsed } = useContext(ChatAnyWhereLayoutContext);

  return (
    <div className={`${prefixCls}-header`}>
      <div className={`${prefixCls}-header-left`}>
        <Link
          to={ROUTES.USER_PLAZA}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            minWidth: 0,
            color: 'inherit',
            textDecoration: 'none',
          }}
          aria-label="首页"
        >
          <img src={USER_PLATFORM_LOGO_URL} alt="" height={32} width={32} style={{ flexShrink: 0, objectFit: 'cover' }} />
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {props.title}
          </span>
        </Link>
      </div>
      {multiple ? (
        <IconButton
          className={`${prefixCls}-header-collapse`}
          bordered={false}
          icon={!collapsed ? <SparkOperateLeftLine /> : <SparkOperateRightLine />}
          onClick={toggleCollapsed}
        />
      ) : null}
    </div>
  );
}
