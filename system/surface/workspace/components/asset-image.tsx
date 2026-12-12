import { useState, type ImgHTMLAttributes } from 'react';

/** One asset-failure rule for workspace images. A failed decorative image
 * (empty alt) renders nothing instead of a broken-image glyph; a failed
 * informative image stays so its alt text remains the fallback. A new src
 * retries: failure is keyed to the src that failed, never sticky. Decode
 * is async by default so no workspace image blocks first paint on decode;
 * only the web-shell wallpaper (the hero/LCP image) claims high fetch
 * priority at its call site. */
export function AssetImage(props: ImgHTMLAttributes<HTMLImageElement>) {
  const [failedSrc, setFailedSrc] = useState<string | undefined>(undefined);
  const failed = failedSrc !== undefined && failedSrc === props.src;
  if (failed && !props.alt) return null;
  return <img alt="" decoding="async" {...props} data-asset-state={failed ? 'failed' : undefined}
    onError={event => { setFailedSrc(props.src); props.onError?.(event); }}/>;
}
