import { useColorScheme } from 'react-native';

import type { AgentName, Tier } from '../api/types';

// Converted from ios/MobiClues/Assets.xcassets/*.colorset (light and dark appearances).
const light = {
  accent: '#c8553d',
  agentAlchemist: '#85471f',
  agentAssessor: '#524794',
  agentCurator: '#1f6b75',
  agentGuardian: '#334d6b',
  agentMerchant: '#6b5214',
  agentReferee: '#85292e',
  agentTutor: '#1f663d',
  ink: '#3b2a20',
  mustard: '#e0a83a',
  paper: '#f6ebd9',
  teal: '#2f7f78',
  surface: '#fff7e8',
  tierN: '#737378',
  tierR: '#2e739e',
  tierSR: '#297a57',
  tierSSR: '#7a529e',
  tierUR: '#9e6b1f',
  secondary: '#3b2a20a6',
  danger: '#b3261e',
  onAccent: '#ffffff',
};

export type Palette = typeof light;

const dark: Palette = {
  accent: '#f08a6c',
  agentAlchemist: '#e69e66',
  agentAssessor: '#b8adf5',
  agentCurator: '#8cd6db',
  agentGuardian: '#9ebde0',
  agentMerchant: '#e6c266',
  agentReferee: '#f08c8f',
  agentTutor: '#85d6a3',
  ink: '#f3e3cc',
  mustard: '#f2c463',
  paper: '#2a2320',
  teal: '#6cc2b8',
  surface: '#3a302a',
  tierN: '#b3b3b8',
  tierR: '#73b8e0',
  tierSR: '#73c799',
  tierSSR: '#c79ee6',
  tierUR: '#edbd61',
  secondary: '#f3e3cca6',
  danger: '#f2b8b5',
  onAccent: '#ffffff',
};

export const palettes = { light, dark };

export function usePalette(): Palette {
  return useColorScheme() === 'dark' ? dark : light;
}

export function tierColor(p: Palette, tier: Tier): string {
  switch (tier) {
    case 'U':
      return p.ink;
    case 'N':
      return p.tierN;
    case 'R':
      return p.tierR;
    case 'SR':
      return p.tierSR;
    case 'SSR':
      return p.tierSSR;
    case 'UR':
      return p.tierUR;
  }
}

export function agentColor(p: Palette, agent: AgentName): string {
  const key = `agent${agent[0].toUpperCase()}${agent.slice(1)}` as keyof Palette;
  return p[key];
}

/** Appends an alpha channel to a #rrggbb colour. */
export function alpha(hex: string, opacity: number): string {
  const base = hex.length === 9 ? hex.slice(0, 7) : hex;
  return `${base}${Math.round(Math.min(Math.max(opacity, 0), 1) * 255)
    .toString(16)
    .padStart(2, '0')}`;
}
