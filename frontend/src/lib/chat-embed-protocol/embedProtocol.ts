/**
 * 对话正文嵌入协议（与助手 / skills 约定，供 Message 渲染使用）
 *
 * 规则摘要：
 * 1. 单段标记：`[[iframe:` … `]]`（`iframe` 小写，大小写敏感）。
 * 2. 块内支持两种形式（优先前者）：
 *    - **JSON**：`[[iframe:{"src":"https://...","height":596}]]`（`height` 可选；可为数字或 "596"/"596px" 字符串；空字符串视为未写）。
 *    - **兼容旧式**：`https://...` 与可选 `height: 596px`，顺序不限（见下方 legacy 规则）。
 * 3. JSON 须为合法 UTF-8；键名 `src`、`height`（小写）。模型误用中文弯引号时尝试归一成 `"` 再 parse。
 * 4. 同一条消息可多次出现；按出现顺序依次解析。
 * 5. 可选尾标 `[[/iframe]]` 在解析前会被移除（仅占位/噪音）。
 * 6. 安全：仅当 src URL 为 https 且 hostname 包含 sundray（不区分大小写）时产出可嵌入段；否则该段整段回退为普通 Markdown 文本。
 * 7. 容错：模型可能在 `?` / `&` 后插入换行；对解析出的 URL 做压行。
 */

export type EmbedSegment =
  | { kind: 'markdown'; text: string }
  | { kind: 'embed'; src: string; heightPx?: number };

const BLOCK_OPEN = '[[iframe:';

/** 协议允许内嵌：hostname 须包含该子串（不区分大小写） */
export const EMBED_HOST_ALLOWED_SUBSTRING = 'sundray';

export function isEmbeddableFilebaseUrl(url: string): boolean {
  try {
    const u = new URL(url.trim());
    const h = u.hostname.toLowerCase();
    const needle = EMBED_HOST_ALLOWED_SUBSTRING.toLowerCase();
    return u.protocol === 'https:' && h.includes(needle);
  } catch {
    return false;
  }
}

/** 去掉 ? / & 后面因换行导致的 URL 断行 */
function collapseQueryLineBreaks(s: string): string {
  return s.replace(/([?&])[\r\n\t ]+/g, '$1');
}

const IFRAME_HEIGHT_DIRECTIVE =
  /\bheight:\s*(\d+(?:\.\d+)?)\s*(?:px)?\s*;?\s*/gi;

const IFRAME_HEIGHT_MIN = 100;
const IFRAME_HEIGHT_MAX = 16000;

function clampIframeHeightPx(v: number): number {
  return Math.min(
    IFRAME_HEIGHT_MAX,
    Math.max(IFRAME_HEIGHT_MIN, Math.round(v)),
  );
}

/** 模型偶发中文弯引号、全角冒号，归一后再 JSON.parse */
function normalizeJsonLikeQuotes(s: string): string {
  return s
    .replace(/\u201c/g, '"')
    .replace(/\u201d/g, '"')
    .replace(/\uff1a/g, ':');
}

/**
 * 块内以 `{` 开头时尝试 JSON；成功则返回 src / height，失败返回 null 走 legacy。
 */
function tryParseIframeJson(inner: string): {
  urlPart: string;
  heightPx?: number;
} | null {
  const t = inner.trim();
  if (!t.startsWith('{')) return null;
  let o: Record<string, unknown>;
  try {
    o = JSON.parse(normalizeJsonLikeQuotes(t)) as Record<string, unknown>;
  } catch {
    return null;
  }
  if (!o || typeof o !== 'object') return null;
  const srcRaw = o.src;
  if (typeof srcRaw !== 'string' || !srcRaw.trim()) return null;
  const urlPart = collapseQueryLineBreaks(srcRaw.trim());
  let heightPx: number | undefined;
  const h = o.height;
  if (h === '' || h === null || h === undefined) {
    /* omit */
  } else if (typeof h === 'number' && Number.isFinite(h) && h > 0) {
    heightPx = clampIframeHeightPx(h);
  } else if (typeof h === 'string' && h.trim()) {
    const tm = h.trim().match(/^(\d+(?:\.\d+)?)\s*(?:px)?$/i);
    if (tm) {
      const v = parseFloat(tm[1]);
      if (Number.isFinite(v) && v > 0) heightPx = clampIframeHeightPx(v);
    }
  }
  return { urlPart, heightPx };
}

/** 旧式：URL 与 height: Npx 混排，去掉 height 指令后剩余为 URL */
function parseIframeBlockInnerLegacy(inner: string): {
  urlPart: string;
  heightPx?: number;
} {
  const collapsed = collapseQueryLineBreaks(inner.trim());
  const heightRe = new RegExp(
    IFRAME_HEIGHT_DIRECTIVE.source,
    IFRAME_HEIGHT_DIRECTIVE.flags,
  );
  let heightPx: number | undefined;
  let m: RegExpExecArray | null;
  while ((m = heightRe.exec(collapsed)) !== null) {
    const v = parseFloat(m[1]);
    if (Number.isFinite(v) && v > 0) {
      heightPx = clampIframeHeightPx(v);
    }
  }
  const stripRe = new RegExp(
    IFRAME_HEIGHT_DIRECTIVE.source,
    IFRAME_HEIGHT_DIRECTIVE.flags,
  );
  const urlPart = collapsed
    .replace(stripRe, '')
    .replace(/\s+/g, ' ')
    .trim();
  return { urlPart, heightPx };
}

function findNextIframeBlock(
  text: string,
  from: number,
): { start: number; end: number; innerRaw: string } | null {
  const start = text.indexOf(BLOCK_OPEN, from);
  if (start === -1) return null;
  const innerBegin = start + BLOCK_OPEN.length;
  const close = text.indexOf(']]', innerBegin);
  if (close === -1) return null;
  return {
    start,
    end: close + 2,
    innerRaw: text.slice(innerBegin, close),
  };
}

/**
 * 将助手 TEXT 正文按协议切成 Markdown 段与可嵌入 URL 段。
 */
export function parseEmbedProtocol(raw: string): EmbedSegment[] {
  const text = raw.replace(/\[\[\/iframe\]\]/g, '');
  const out: EmbedSegment[] = [];
  let lastIndex = 0;

  while (true) {
    const block = findNextIframeBlock(text, lastIndex);
    if (!block) {
      if (lastIndex < text.length) {
        out.push({ kind: 'markdown', text: text.slice(lastIndex) });
      }
      break;
    }
    if (block.start > lastIndex) {
      out.push({ kind: 'markdown', text: text.slice(lastIndex, block.start) });
    }
    const jsonParsed = tryParseIframeJson(block.innerRaw);
    const { urlPart, heightPx } =
      jsonParsed ?? parseIframeBlockInnerLegacy(block.innerRaw);
    if (isEmbeddableFilebaseUrl(urlPart)) {
      out.push({
        kind: 'embed',
        src: urlPart.trim(),
        ...(heightPx !== undefined ? { heightPx } : {}),
      });
    } else {
      out.push({
        kind: 'markdown',
        text: text.slice(block.start, block.end),
      });
    }
    lastIndex = block.end;
  }
  return out;
}
