/**
 * 对话正文嵌入协议（与助手 / skills 约定，供 Message 渲染使用）
 *
 * 规则摘要：
 * 1. 起始标记：字面量 [[iframe]]（大小写敏感）。
 * 2. 标记后可有任意空白（含换行），随后是第一个嵌入 URL：自 https:// 起至下一个空白或行尾。
 * 3. 允许与标记同一行：`[[iframe]] https://example.com/path?a=1`
 * 4. 同一条消息可多次出现；按出现顺序依次解析。
 * 5. 可选尾标 `[[/iframe]]` 在解析前会被移除（仅占位/噪音，不参与 URL 截取）。
 * 6. 安全：仅当 URL 为 https 且 hostname === filebase.sundray.com 时产出可嵌入段；否则该次匹配整段回退为普通 Markdown 文本（原样显示）。
 * 7. 容错：模型常在 `?` 或 `&` 后插入换行，会把查询串拆断；解析前在标记后的片段上压行再取 URL，并用最小原始长度对齐消费位置。
 */

export type EmbedSegment =
  | { kind: 'markdown'; text: string }
  | { kind: 'embed'; src: string };

const MARKER = /\[\[iframe\]\]/g;
const URL_AFTER = /^\s*(https:\/\/[^\s\n]+)/;

/** 协议允许内嵌的白名单主机（与业务表单域一致） */
export const EMBED_ALLOWED_HOST = 'filebase.sundray.com';

export function isEmbeddableFilebaseUrl(url: string): boolean {
  try {
    const u = new URL(url.trim());
    return u.protocol === 'https:' && u.hostname === EMBED_ALLOWED_HOST;
  } catch {
    return false;
  }
}

/** 去掉 ? / & 后面因换行导致的 URL 断行，便于正则一次性匹配完整 query */
function collapseQueryLineBreaks(s: string): string {
  return s.replace(/([?&])[\r\n\t ]+/g, '$1');
}

/**
 * 在原始「标记后」子串上，用压行后的前缀匹配 URL；返回 URL 与在原始子串中应消费的字节数。
 */
function matchIframeUrlAfterMarker(afterRaw: string): {
  url: string;
  rawConsumed: number;
} | null {
  const collapsed = collapseQueryLineBreaks(afterRaw);
  const urlMatch = collapsed.match(URL_AFTER);
  if (!urlMatch) return null;
  const url = urlMatch[1];
  const fullCollapsedMatch = urlMatch[0];
  for (let n = 1; n <= afterRaw.length; n++) {
    if (collapseQueryLineBreaks(afterRaw.slice(0, n)) === fullCollapsedMatch) {
      return { url, rawConsumed: n };
    }
  }
  return null;
}

/**
 * 将助手 TEXT 正文按协议切成 Markdown 段与可嵌入 URL 段。
 */
export function parseEmbedProtocol(raw: string): EmbedSegment[] {
  const text = raw.replace(/\[\[\/iframe\]\]/g, '');
  const out: EmbedSegment[] = [];
  let lastIndex = 0;
  let m: RegExpExecArray | null;

  const re = new RegExp(MARKER.source, 'g');
  while ((m = re.exec(text)) !== null) {
    if (m.index > lastIndex) {
      out.push({
        kind: 'markdown',
        text: text.slice(lastIndex, m.index),
      });
    }
    const afterRaw = text.slice(m.index + m[0].length);
    const matched = matchIframeUrlAfterMarker(afterRaw);
    if (!matched) {
      out.push({ kind: 'markdown', text: m[0] });
      lastIndex = m.index + m[0].length;
      re.lastIndex = lastIndex;
      continue;
    }
    const { url, rawConsumed } = matched;
    const totalConsumed = m[0].length + rawConsumed;
    if (isEmbeddableFilebaseUrl(url)) {
      out.push({ kind: 'embed', src: url.trim() });
    } else {
      out.push({
        kind: 'markdown',
        text: text.slice(m.index, m.index + totalConsumed),
      });
    }
    lastIndex = m.index + totalConsumed;
    re.lastIndex = lastIndex;
  }
  if (lastIndex < text.length) {
    out.push({ kind: 'markdown', text: text.slice(lastIndex) });
  }
  return out;
}
