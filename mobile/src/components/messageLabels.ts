import type { AgentName } from '../api/types';

// Stored messages use the published API role IDs.
export const AGENT_LABEL: Record<AgentName, string> = {
  curator: 'Item creation',
  alchemist: 'Item fusion',
  assessor: 'Relevance scoring',
  tutor: 'MobiClues Tutor',
  referee: 'Guess',
  merchant: 'Item exchange',
  guardian: 'Session',
};
