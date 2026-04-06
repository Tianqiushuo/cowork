/**
 * 替换 @agentscope-ai/chat 包内 AgentScopeRuntime/Response/Message.js（由 vite 别名指向）。
 * TEXT 块先按协议解析 {@link parseEmbedProtocol}；流式下可能有多条连续 TEXT（标记被拆成 [[ifr + ame]]），须拼接后再解析。
 */
import React from 'react';
import { Markdown } from '@agentscope-ai/chat';
import {
  AgentScopeRuntimeContentType,
  AgentScopeRuntimeRunStatus,
  type IAgentScopeRuntimeMessage,
} from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/AgentScopeRuntime/types.js';
import Images from '@agentscope-ai/chat/lib/DefaultCards/Images';
import Videos from '@agentscope-ai/chat/lib/DefaultCards/Videos';
import Files from '@agentscope-ai/chat/lib/DefaultCards/Files';
import Audios from '@agentscope-ai/chat/lib/DefaultCards/Audios';
import { useChatAnywhereOptions } from '@agentscope-ai/chat/lib/AgentScopeRuntimeWebUI/core/Context/ChatAnywhereOptionsContext.js';
import { parseEmbedProtocol } from './embedProtocol';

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
                minHeight: 560,
                border: 'none',
                display: 'block',
              }}
              sandbox={IFRAME_SANDBOX}
              loading="lazy"
              referrerPolicy="no-referrer-when-downgrade"
            />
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

  const nodes: React.ReactNode[] = [];
  let i = 0;
  const content = data.content;

  while (i < content.length) {
    const item = content[i] as unknown as {
      type: string;
      text?: string;
      status?: string;
      refusal?: string;
      image_url?: string;
      video_url?: string;
      video_poster?: string;
      file_url?: string;
      file_name?: string;
      fileName?: string;
      file_id?: string;
      file_size?: number;
      audio_url?: string;
      data?: string;
    };

    if (item.type === AgentScopeRuntimeContentType.TEXT) {
      const start = i;
      const parts: string[] = [];
      let cursor = false;
      while (i < content.length) {
        const t = content[i] as unknown as {
          type: string;
          text?: string;
          status?: string;
        };
        if (t.type !== AgentScopeRuntimeContentType.TEXT) break;
        parts.push(t.text ?? '');
        if (t.status === AgentScopeRuntimeRunStatus.InProgress) cursor = true;
        i += 1;
      }
      nodes.push(
        <TextWithEmbeds
          key={`text-${start}`}
          text={parts.join('')}
          cursor={cursor}
        />,
      );
      continue;
    }

    const index = i;
    switch (item.type) {
      case AgentScopeRuntimeContentType.REFUSAL:
        nodes.push(
          <Markdown
            raw
            key={index}
            content={item.refusal ?? ''}
          />,
        );
        break;
      case AgentScopeRuntimeContentType.IMAGE:
        nodes.push(
          <Images
            key={index}
            data={[{ url: formatMediaURL(item.image_url) }]}
          />,
        );
        break;
      case AgentScopeRuntimeContentType.VIDEO:
        nodes.push(
          <Videos
            key={index}
            data={[
              {
                src: formatMediaURL(item.video_url) ?? '',
                poster: formatMediaURL(item.video_poster) ?? '',
              },
            ]}
          />,
        );
        break;
      case AgentScopeRuntimeContentType.FILE:
        nodes.push(
          <Files
            key={index}
            data={[
              {
                url: formatMediaURL(item.file_url),
                name: item.file_name || item.fileName || item.file_id,
                size: item.file_size,
              },
            ]}
          />,
        );
        break;
      case AgentScopeRuntimeContentType.AUDIO:
        nodes.push(
          <Audios
            key={index}
            data={[
              {
                src: formatMediaURL(item.audio_url || item.data) ?? '',
              },
            ]}
          />,
        );
        break;
      default:
        nodes.push(
          <div key={index}>{JSON.stringify(item)}</div>,
        );
    }
    i += 1;
  }

  return <>{nodes}</>;
});
