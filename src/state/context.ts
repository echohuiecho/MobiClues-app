import { createContext } from 'react';

import type { AppModel } from './app';

// Kept in its own module so Fast Refresh of the models does not create a second context.
export const AppContext = createContext<AppModel | null>(null);
