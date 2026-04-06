/**
 * 替换 @agentscope-ai/chat 包内 AgentScopeRuntime/Response/Message.js（由 vite 别名指向）。
 * 在标准 TEXT → Markdown 行为上增加 {@link parseEmbedProtocol} 的嵌入段渲染。
 */
import React from 'react';
import { Markdown } from '@agentscope-ai/chat';
import {
  AgentScopeRuntimeContentType,
  AgentScopeRuntimeRunStatus,
  type IAgentScopeRuntimeMessage,
  type IContent,
} from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/AgentScopeRuntime/types.js';
import Images from '@agentscope-ai/chat/lib/DefaultCards/Images';
import Videos from '@agentscope-ai/chat/lib/DefaultCards/Videos';
import Files from '@agentscope-ai/chat/lib/DefaultCards/Files';
import Audios from '@agentscope-ai/chat/lib/DefaultCards/Audios';
import { useChatAnywhereOptions } from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/Context/ChatAnywhereOptionsContext.js';
import { parseEmbedProtocol } from './embedProtocol';

/**
 * SSE 可能把同一段助手正文拆成多条 TEXT（例如先出 [[iframe: 再出 URL 与 ]]），
 * 单条解析永远匹配不到完整块；合并后再走 [[iframe:...]] 协议（JSON 或 URL+height 兼容）。
 */
function mergeConsecutiveTextBlocks(content: IContent[]): IContent[] {
  if (!content?.length) return content;
  const out: IContent[] = [];
  for (const item of content) {
    if (item.type !== AgentScopeRuntimeContentType.TEXT) {
      out.push(item);
      continue;
    }
    const prev = out[out.length - 1];
    if (prev && prev.type === AgentScopeRuntimeContentType.TEXT) {
      const a = prev as IContent & { text?: string };
      const b = item as IContent & { text?: string };
      const inProgress =
        item.status === AgentScopeRuntimeRunStatus.InProgress ||
        prev.status === AgentScopeRuntimeRunStatus.InProgress;
      out[out.length - 1] = {
        ...prev,
        text: `${a.text ?? ''}${b.text ?? ''}`,
        status: inProgress
          ? AgentScopeRuntimeRunStatus.InProgress
          : prev.status,
      } as IContent;
    } else {
      out.push({ ...item });
    }
  }
  return out;
}

const IFRAME_SANDBOX =
  'allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox';

const TextWithEmbeds = React.memo(function TextWithEmbeds({
  text,
  cursor,
}: {
  text: string;
  cursor: boolean;
}) {
  const segments = parseEmbedProtocol(text);
  if (segments.length === 0) {
    return <Markdown content={text} cursor={cursor} />;
  }
  if (segments.length === 1 && segments[0].kind === 'markdown') {
    return <Markdown content={segments[0].text} cursor={cursor} />;
  }

  let lastMd = -1;
  segments.forEach((s, i) => {
    if (s.kind === 'markdown' && s.text) lastMd = i;
  });

  return (
    <>
      {segments.map((s, i) => {
        if (s.kind === 'markdown') {
          if (!s.text) return null;
          return (
            <Markdown
              key={i}
              content={s.text}
              cursor={cursor && i === lastMd}
            />
          );
        }
        return (
          <div
            key={i}
            style={{
              margin: '12px 0',
              borderRadius: 8,
              overflow: 'hidden',
              border: '1px solid var(--ant-color-border-secondary, #f0f0f0)',
              background: 'var(--ant-color-fill-quaternary, #fafafa)',
            }}
          >
            <iframe
              title="嵌入页面"
              src={s.src}
              style={{
                width: '100%',
                ...(s.heightPx !== undefined
                  ? { height: s.heightPx, minHeight: s.heightPx }
                  : { minHeight: 560 }),
                border: 'none',
                display: 'block',
              }}
              sandbox={IFRAME_SANDBOX}
              loading="lazy"
              referrerPolicy="no-referrer-when-downgrade"
            />
            <div
              style={{
                padding: '8px 12px',
                fontSize: 12,
                lineHeight: 1.5,
                borderTop: '1px solid var(--ant-color-border-secondary, #f0f0f0)',
                background: 'var(--ant-color-bg-container, #fff)',
              }}
            >
              <a
                href={s.src}
                target="_blank"
                rel="noopener noreferrer"
                style={{ color: 'var(--ant-color-primary, #1677ff)' }}
              >
                新标签页打开
              </a>
              <span
                style={{
                  marginLeft: 8,
                  color: 'var(--ant-color-text-tertiary, rgba(0,0,0,0.45))',
                }}
              >
                内嵌为跨域页面；若空白，多为目标站拒绝被本平台嵌入或企业网关脚本拦截。
              </span>
            </div>
          </div>
        );
      })}
    </>
  );
});

export default React.memo(function Message({
  data,
}: {
  data: IAgentScopeRuntimeMessage;
}) {
  const replaceMediaURL = useChatAnywhereOptions((v) => v.api?.replaceMediaURL);
  const formatMediaURL = React.useCallback(
    (u?: string) => {
      if (!u) return u;
      return replaceMediaURL?.(u) || u;
    },
    [replaceMediaURL],
  );

  if (!data.content?.length) return null;

  const mergedContent = mergeConsecutiveTextBlocks(data.content);

  return (
    <>
      {mergedContent.map((item, index) => {
        switch (item.type) {
          case AgentScopeRuntimeContentType.TEXT:
            return (
              <TextWithEmbeds
                key={index}
                text={item.text ?? ''}
                cursor={item.status === AgentScopeRuntimeRunStatus.InProgress}
              />
            );
          case AgentScopeRuntimeContentType.REFUSAL:
            return (
              <Markdown raw key={index} content={item.refusal ?? ''} />
            );
          case AgentScopeRuntimeContentType.IMAGE:
            return (
              <Images
                key={index}
                data={[{ url: formatMediaURL(item.image_url) }]}
              />
            );
          case AgentScopeRuntimeContentType.VIDEO:
            return (
              <Videos
                key={index}
                data={[
                  {
                    src: formatMediaURL(item.video_url) ?? '',
                    poster: formatMediaURL(item.video_poster) ?? '',
                  },
                ]}
              />
            );
          case AgentScopeRuntimeContentType.FILE:
            return (
              <Files
                key={index}
                data={[
                  {
                    url: formatMediaURL(item.file_url),
                    name: item.file_name || item.fileName || item.file_id,
                    size: item.file_size,
                  },
                ]}
              />
            );
          case AgentScopeRuntimeContentType.AUDIO:
            return (
              <Audios
                key={index}
                data={[
                  { src: formatMediaURL(item.audio_url || item.data) ?? '' },
                ]}
              />
            );
          default:
            return <div key={index}>{JSON.stringify(item)}</div>;
        }
      })}
    </>
  );
});
