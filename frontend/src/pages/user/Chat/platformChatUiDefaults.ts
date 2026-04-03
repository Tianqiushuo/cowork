/**
 * 与 CoPaw console OptionsPanel/defaultConfig + Chat/index 中 spread 的 UI 配置对齐，
 * 保证欢迎区、主题色、输入区说明等与 console 一致。
 */
import React from 'react';
import type { TFunction } from 'i18next';
import { WelcomePrompts } from '@agentscope-ai/chat';

/**
 * 与 `patches/@agentscope-ai+chat+*.patch` 里 Input 组件监听的事件名一致。
 * 使用 welcome.render 只派发该事件、不调用 onSubmit，避免依赖库内对 promptClickFillsInput 的读取。
 */
export const PLATFORM_CHAT_SENDER_FILL_EVENT = 'handleSetSenderContent';

export function dispatchPlatformChatSenderFill(query: string) {
  document.dispatchEvent(
    new CustomEvent(PLATFORM_CHAT_SENDER_FILL_EVENT, { detail: { query } }),
  );
}

/** 库内 Welcome.render 的 props 形状（仅用到展示字段） */
type PlatformWelcomeRenderProps = {
  greeting?: string | React.ReactElement;
  description?: string | React.ReactElement;
  avatar?: string | React.ReactElement;
  prompts?: (
    | { label?: string; value: string; icon?: React.ReactElement }
    | string
  )[];
  onSubmit: (data: { query: string; fileList?: any[] }) => void;
};

const platformWelcomeRender = (props: PlatformWelcomeRenderProps) =>
  React.createElement(WelcomePrompts, {
    greeting: props.greeting,
    avatar: props.avatar,
    description: props.description,
    prompts: props.prompts,
    onClick: dispatchPlatformChatSenderFill,
  });

/** CoPaw console 欢迎头像（与 console Chat 中 nick/avatar 一致） */
export const DEFAULT_ASSISTANT_AVATAR =
  'https://gw.alicdn.com/imgextra/i2/O1CN01pyXzjQ1EL1PuZMlSd_!!6000000000334-2-tps-288-288.png';

/** 从后端 example_questions JSON 提取为聊天快捷 prompt（支持 title/content/value） */
export function exampleQuestionsToPrompts(raw: unknown): { value: string }[] {
  if (!Array.isArray(raw)) return [];
  const out: { value: string }[] = [];
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue;
    const o = item as Record<string, unknown>;
    const pick = (v: unknown) => (typeof v === 'string' ? v.trim() : '');
    const text = pick(o.value) || pick(o.content) || pick(o.title);
    if (text) out.push({ value: text });
  }
  return out;
}

/** 工作区详情里与聊天欢迎区相关的字段（避免强依赖完整 Workspace 类型） */
export type WorkspaceChatUiSource = {
  name?: string | null;
  template_name?: string | null;
  chat_welcome_content?: string | null;
  chat_app_description?: string | null;
  chat_icon_url?: string | null;
  avatar_url?: string | null;
  /** 个人工作区应用图标（与卡片一致）；后端 GET 会并入 chat_icon_url，此处作兜底 */
  instance_config?: { display_icon_url?: string | null } | null;
  chat_example_questions?: unknown;
};

export function mergeChatLeftHeaderTitle(t: TFunction, workspace: WorkspaceChatUiSource | null | undefined): string {
  const fallback = t('chat.header_title');
  const n = workspace?.name?.trim() || workspace?.template_name?.trim();
  return n || fallback;
}

export function mergeWelcomeWithWorkspace(
  t: TFunction,
  workspace: WorkspaceChatUiSource | null | undefined,
) {
  const defaults = getPlatformChatUiDefaults(t).welcome;
  if (!workspace) {
    return {
      nick: defaults.nick,
      greeting: defaults.greeting,
      description: defaults.description,
      avatar: defaults.avatar,
      prompts: [...defaults.prompts],
      render: platformWelcomeRender,
    };
  }
  const nick =
    workspace.name?.trim() ||
    workspace.template_name?.trim() ||
    defaults.nick;
  const greeting = workspace.chat_welcome_content?.trim() || defaults.greeting;
  const description = workspace.chat_app_description?.trim() || defaults.description;
  const iconFromConfig = workspace.instance_config?.display_icon_url?.trim();
  const avatar =
    workspace.chat_icon_url?.trim() ||
    iconFromConfig ||
    workspace.avatar_url?.trim() ||
    defaults.avatar;
  const parsed = exampleQuestionsToPrompts(workspace.chat_example_questions);
  const prompts = parsed.length > 0 ? parsed : [...defaults.prompts];
  return {
    nick,
    greeting,
    description,
    avatar,
    prompts,
    render: platformWelcomeRender,
  };
}

export function getPlatformChatUiDefaults(t: TFunction) {
  return {
    theme: {
      colorPrimary: '#FF7F16',
      darkMode: false,
      prefix: 'copaw',
      leftHeader: {
        logo: '',
        title: t('chat.header_title'),
      },
    },
    welcome: {
      nick: t('chat.assistant_nick'),
      greeting: t('chat.welcome_greeting'),
      description: t('chat.welcome_description'),
      avatar: DEFAULT_ASSISTANT_AVATAR,
      prompts: [
        { value: t('chat.welcome_prompt1') },
        { value: t('chat.welcome_prompt2') },
      ],
    },
    sender: {
      attachments: true,
      maxLength: 10000,
      disclaimer: t('chat.welcome_disclaimer'),
      placeholder: t('chat.input_placeholder'),
    },
    api: {
      baseURL: '',
      token: '',
    },
  } as const;
}

/** 将会话里相对存储路径转为前端可请求的 URL */
export function makeReplaceMediaURL(workspaceId: number) {
  return (url: string): string => {
    if (!url) return '';
    if (url.startsWith('http://') || url.startsWith('https://')) return url;
    if (url.startsWith('/api/')) return url;
    const clean = url.replace(/^\/+/, '');
    return `/api/v1/user/chat/files/${workspaceId}/${clean}`;
  };
}
