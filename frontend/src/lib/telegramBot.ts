import { useEffect, useState } from 'react';
import { TelegramAuth } from './api';

export const DEFAULT_BOT_USERNAME = 'grandec_uz_bot';

let cachedUsername: string | null = null;
let inflight: Promise<string> | null = null;

function cleanUsername(raw: string | null | undefined): string {
  const cleaned = (raw || '').trim().replace(/^@+/, '');
  return cleaned || DEFAULT_BOT_USERNAME;
}

export function getTelegramBotUsername(): string {
  return cachedUsername || DEFAULT_BOT_USERNAME;
}

export function getTelegramBotUrl(startParam?: string): string {
  const base = `https://t.me/${getTelegramBotUsername()}`;
  return startParam ? `${base}?start=${encodeURIComponent(startParam)}` : base;
}

export function fetchTelegramBotUsername(): Promise<string> {
  if (cachedUsername) return Promise.resolve(cachedUsername);
  if (!inflight) {
    inflight = TelegramAuth.getConfig()
      .then((cfg) => {
        cachedUsername = cleanUsername(cfg.bot_username);
        return cachedUsername;
      })
      .catch(() => DEFAULT_BOT_USERNAME)
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

export function useTelegramBotUsername(): string {
  const [username, setUsername] = useState<string>(() => getTelegramBotUsername());

  useEffect(() => {
    let alive = true;
    fetchTelegramBotUsername().then((resolved) => {
      if (alive && resolved) setUsername(resolved);
    });
    return () => {
      alive = false;
    };
  }, []);

  return username;
}
