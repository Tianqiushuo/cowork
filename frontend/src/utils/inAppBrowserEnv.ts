/** 企业微信内置浏览器（含移动端 WebView） */
export function isWxWorkClient(): boolean {
  if (typeof navigator === 'undefined') return false;
  return /wxwork/i.test(navigator.userAgent || '');
}

export function isIOSUserAgent(): boolean {
  if (typeof navigator === 'undefined') return false;
  return /iP(hone|od|ad)/i.test(navigator.userAgent || '');
}
