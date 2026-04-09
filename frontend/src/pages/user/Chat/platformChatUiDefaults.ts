/**
 * 与 CoPaw console OptionsPanel/defaultConfig + Chat/index 中 spread 的 UI 配置对齐，
 * 保证欢迎区、主题色、输入区说明等与 console 一致。
 */
import React from 'react';
import { WelcomePrompts } from '@agentscope-ai/chat';
import { emit } from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/Context/useChatAnywhereEventEmitter';
import type { TFunction } from 'i18next';

function setPromptIntoSenderInput(query: string) {
  if (typeof document === 'undefined') return false;

  const input = document.querySelector<HTMLTextAreaElement | HTMLInputElement>(
    '.copaw-sender textarea, .copaw-sender .ant-input, textarea, input.ant-input',
  );
  if (!input) return false;

  const prototype =
    input instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(prototype, 'value')?.set;

  if (setter) setter.call(input, query);
  else input.value = query;

  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.dispatchEvent(new Event('change', { bubbles: true }));
  input.focus();
  const length = query.length;
  input.setSelectionRange?.(length, length);
  return true;
}

function fillSenderWithPrompt(query: string) {
  if (setPromptIntoSenderInput(query)) return;

  emit({
    type: 'handleSetSenderContent',
    data: { query },
  });
}

/**
 * 显式接管示例问题点击行为，只回填输入框，不直接 submit。
 * 这样即使库内部 Welcome 的默认分支变化，平台行为也保持稳定。
 */
const WELCOME_PROMPT_FILLS_INPUT = {
  promptClickFillsInput: true as const,
  render: (props: {
    greeting?: string | React.ReactElement;
    description?: string | React.ReactElement;
    avatar?: string | React.ReactElement;
    prompts?: { value: string; label?: string; icon?: React.ReactElement }[];
    onClick?: (query: string) => void;
  }) =>
    React.createElement(WelcomePrompts, {
      greeting: props.greeting,
      avatar: props.avatar,
      description: props.description,
      prompts: props.prompts,
      onClick: props.onClick ?? fillSenderWithPrompt,
    }),
};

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
      ...WELCOME_PROMPT_FILLS_INPUT,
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
    ...WELCOME_PROMPT_FILLS_INPUT,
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
