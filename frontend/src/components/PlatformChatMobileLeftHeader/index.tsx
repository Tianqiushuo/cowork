import { Button, Typography } from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';
import { useProviderContext } from '@agentscope-ai/chat';

/**
 * 窄屏顶栏：左侧返回 + Agent 名称（超出省略）。需放在 AgentScopeRuntimeWebUI 内以读取 prefix。
 */
export function PlatformChatMobileLeftHeader(props: {
  title: string;
  onBack: () => void;
}) {
  const { getPrefixCls } = useProviderContext();
  const sessionsPrefix = getPrefixCls('chat-anywhere-sessions');

  return (
    <div className={`${sessionsPrefix}-header`} style={{ flex: 1, minWidth: 0, padding: 0, height: '100%' }}>
      <div className={`${sessionsPrefix}-header-left`} style={{ minWidth: 0, flex: 1, gap: 4 }}>
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          onClick={props.onBack}
          aria-label="返回"
          style={{ flexShrink: 0 }}
        />
        <Typography.Text
          ellipsis={{ tooltip: false }}
          style={{ flex: 1, minWidth: 0, margin: 0 }}
        >
          {props.title}
        </Typography.Text>
      </div>
    </div>
  );
}
