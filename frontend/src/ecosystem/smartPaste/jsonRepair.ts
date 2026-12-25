/**
 * Zero-eval tolerant JSON pre-processor & auto-repair for GRANDEC Smart Paste 2.0.
 * Strictly uses JSON.parse — NEVER eval() or Function().
 */

export type ClientRepairKind =
  | 'stripped_bom'
  | 'extracted_markdown_fence'
  | 'stripped_commentary'
  | 'removed_trailing_commas'
  | 'normalized_smart_quotes';

export interface ClientJsonRepairResult {
  ok: boolean;
  repairedText: string;
  formattedText: string;
  parsed: unknown | null;
  repairs: ClientRepairKind[];
  errorMessage: string | null;
}

const FENCE_RE = /```(?:json|jsonc|javascript|js)?\s*\n?([\s\S]*?)```/i;

function extractBalancedJsonBlock(text: string): string | null {
  let start = -1;
  let openCh = '';
  let closeCh = '';
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === '{') {
      start = i;
      openCh = '{';
      closeCh = '}';
      break;
    }
    if (ch === '[') {
      start = i;
      openCh = '[';
      closeCh = ']';
      break;
    }
  }
  if (start < 0) return null;

  let depth = 0;
  let inStr = false;
  let escaped = false;
  for (let j = start; j < text.length; j += 1) {
    const ch = text[j];
    if (inStr) {
      if (escaped) {
        escaped = false;
      } else if (ch === '\\') {
        escaped = true;
      } else if (ch === '"') {
        inStr = false;
      }
      continue;
    }
    if (ch === '"') {
      inStr = true;
    } else if (ch === openCh) {
      depth += 1;
    } else if (ch === closeCh) {
      depth -= 1;
      if (depth === 0) {
        return text.slice(start, j + 1);
      }
    }
  }
  return text.slice(start);
}

function removeTrailingCommas(text: string): { text: string; changed: boolean } {
  const out: string[] = [];
  let inStr = false;
  let escaped = false;
  let changed = false;

  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (inStr) {
      out.push(ch);
      if (escaped) {
        escaped = false;
      } else if (ch === '\\') {
        escaped = true;
      } else if (ch === '"') {
        inStr = false;
      }
      continue;
    }
    if (ch === '"') {
      inStr = true;
      out.push(ch);
      continue;
    }
    if (ch === ',') {
      let k = i + 1;
      while (k < text.length && (text[k] === ' ' || text[k] === '\t' || text[k] === '\r' || text[k] === '\n')) {
        k += 1;
      }
      if (k < text.length && (text[k] === '}' || text[k] === ']')) {
        changed = true;
        continue;
      }
    }
    out.push(ch);
  }
  return { text: out.join(''), changed };
}

export function repairAndParseJson(rawInput: string): ClientJsonRepairResult {
  const repairs: ClientRepairKind[] = [];
  let text = String(rawInput ?? '');

  if (!text.trim()) {
    return {
      ok: false,
      repairedText: '',
      formattedText: '',
      parsed: null,
      repairs,
      errorMessage: null,
    };
  }

  if (text.startsWith('\ufeff') || text.includes('\u200b')) {
    text = text.replace(/^\ufeff+/, '').replace(/\u200b/g, '');
    repairs.push('stripped_bom');
  }

  text = text.trim();

  const fence = FENCE_RE.exec(text);
  if (fence && fence[1]) {
    text = fence[1].trim();
    repairs.push('extracted_markdown_fence');
  }

  if (text && text[0] !== '{' && text[0] !== '[') {
    const extracted = extractBalancedJsonBlock(text);
    if (extracted) {
      text = extracted.trim();
      repairs.push('stripped_commentary');
    }
  } else if (text) {
    const extracted = extractBalancedJsonBlock(text);
    if (extracted && extracted.length < text.length) {
      text = extracted.trim();
      repairs.push('stripped_commentary');
    }
  }

  const commaPass = removeTrailingCommas(text);
  if (commaPass.changed) {
    text = commaPass.text;
    repairs.push('removed_trailing_commas');
  }

  try {
    const parsed: unknown = JSON.parse(text);
    return {
      ok: true,
      repairedText: text,
      formattedText: JSON.stringify(parsed, null, 2),
      parsed,
      repairs,
      errorMessage: null,
    };
  } catch (firstErr) {
    if (/[\u201c\u201d\u201e]/.test(text)) {
      let fixed = text.replace(/[\u201c\u201d\u201e]/g, '"');
      const commaPass2 = removeTrailingCommas(fixed);
      if (commaPass2.changed) {
        fixed = commaPass2.text;
        if (!repairs.includes('removed_trailing_commas')) {
          repairs.push('removed_trailing_commas');
        }
      }
      try {
        const parsed: unknown = JSON.parse(fixed);
        repairs.push('normalized_smart_quotes');
        return {
          ok: true,
          repairedText: fixed,
          formattedText: JSON.stringify(parsed, null, 2),
          parsed,
          repairs,
          errorMessage: null,
        };
      } catch {
        // Fall through to initial error message
      }
    }

    return {
      ok: false,
      repairedText: text,
      formattedText: text,
      parsed: null,
      repairs,
      errorMessage: firstErr instanceof Error ? firstErr.message : 'Invalid JSON',
    };
  }
}
