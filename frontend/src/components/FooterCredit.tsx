import type { MouseEvent } from 'react';
import { openExternalLink } from '../pages/tma/telegram';

const AUTHOR_INSTAGRAM_URL = 'https://www.instagram.com/rozievkomiljon/';

export default function FooterCredit({ compact = false }: { compact?: boolean }) {
  const handleClick = (e: MouseEvent<HTMLAnchorElement>) => {
    if (openExternalLink(AUTHOR_INSTAGRAM_URL)) {
      e.preventDefault();
    }
  };

  return (
    <footer className={`gx-footer-credit${compact ? ' is-compact' : ''}`}>
      <a
        href={AUTHOR_INSTAGRAM_URL}
        target="_blank"
        rel="noopener noreferrer"
        className="gx-footer-credit__link"
        onClick={handleClick}
      >
        Websayt Komiljon Ro‘ziyev tomonidan tayyorlandi
      </a>
    </footer>
  );
}
