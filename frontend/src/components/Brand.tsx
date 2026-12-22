import type { ReactNode } from 'react';

/**
 * GRANDEC brand lockup: the gold-green Humo mark (public/logo-mark.png,
 * resized derivatives in public/brand/) with "GRANDEC / ACADEMIC EDTECH".
 * The mark keeps the original shape, colours and 765:777 ratio.
 */
export function BrandMark({ size = 34, className = '' }: { size?: number; className?: string }) {
  const width = Math.round((size * 765) / 777);
  return (
    <picture>
      <source type="image/webp" srcSet="/brand/humo-72.webp 1x, /brand/humo-144.webp 2x" />
      <img
        src="/brand/humo-72.png"
        srcSet="/brand/humo-72.png 1x, /brand/humo-144.png 2x"
        width={width}
        height={size}
        alt=""
        decoding="async"
        className={`gx-brand__mark ${className}`.trim()}
        style={{ width, height: size }}
      />
    </picture>
  );
}

export default function Brand({
  size = 'md',
  onHero = false,
  label = 'GRANDEC',
  children,
}: {
  size?: 'sm' | 'md';
  onHero?: boolean;
  label?: string;
  children?: ReactNode;
}) {
  return (
    <span className={`gx-brand${size === 'sm' ? ' gx-brand--sm' : ''}${onHero ? ' gx-brand--on-hero' : ''}`}>
      <BrandMark size={size === 'sm' ? 30 : 35} />
      <span className="gx-brand__type">
        <span className="gx-brand__name">{label}</span>
        <span className="gx-brand__sub">ACADEMIC EDTECH</span>
      </span>
      {children}
    </span>
  );
}
