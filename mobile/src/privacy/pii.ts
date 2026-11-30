import patternFile from '../../../server/contracts/pii_patterns.json';

export interface PIIPattern {
  name: string;
  regex: string;
  requiresLuhn: boolean;
}

export interface PIIMatch {
  patternName: string;
  excerpt: string;
}

interface PatternFile {
  patterns: { name: string; regex: string; luhn?: boolean }[];
}

export function loadPatterns(file: PatternFile): PIIPattern[] {
  return file.patterns.map((entry) => ({ name: entry.name, regex: entry.regex, requiresLuhn: entry.luhn ?? false }));
}

export function passesLuhn(digits: string): boolean {
  if (digits.length < 13 || digits.length > 19 || !/^\d+$/.test(digits)) return false;
  let sum = 0;
  const reversed = [...digits].reverse();
  reversed.forEach((character, offset) => {
    const digit = Number(character);
    if (offset % 2 === 0) {
      sum += digit;
    } else {
      const doubled = digit * 2;
      sum += doubled > 9 ? doubled - 9 : doubled;
    }
  });
  return sum % 10 === 0;
}

/**
 * The shared personal-data patterns from server/contracts/pii_patterns.json, matched case-insensitively.
 * The server uses the same file, so phone and server agree on what counts.
 */
export class TextPIIScanner {
  private readonly compiled: { pattern: PIIPattern; expression: RegExp | null }[];

  constructor(readonly patterns: PIIPattern[]) {
    this.compiled = patterns.map((pattern) => {
      try {
        return { pattern, expression: new RegExp(pattern.regex, 'gi') };
      } catch {
        return { pattern, expression: null };
      }
    });
  }

  static bundled(): TextPIIScanner {
    return new TextPIIScanner(loadPatterns(patternFile as PatternFile));
  }

  matchLine(line: string): PIIMatch | null {
    for (const { pattern, expression } of this.compiled) {
      if (!expression) continue;
      expression.lastIndex = 0;
      for (const found of line.matchAll(expression)) {
        const excerpt = found[0];
        if (pattern.requiresLuhn && !passesLuhn(excerpt.replace(/\D/g, ''))) continue;
        return { patternName: pattern.name, excerpt };
      }
    }
    return null;
  }

  match(lines: string[]): PIIMatch | null {
    for (const line of lines) {
      const found = this.matchLine(line);
      if (found) return found;
    }
    return null;
  }
}
