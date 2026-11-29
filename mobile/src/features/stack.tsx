import { Stack } from 'expo-router';
import type { ReactNode } from 'react';

import { usePalette } from '../theme/colors';
import { PIXEL_FONT } from '../theme/type';

/** The header style every tab's stack shares. */
export function TabStack({ children }: { children?: ReactNode }) {
  const p = usePalette();
  return (
    <Stack
      screenOptions={{
        headerTitleStyle: { fontFamily: PIXEL_FONT, color: p.ink },
        headerLargeTitleStyle: { fontFamily: PIXEL_FONT, color: p.ink },
        headerTintColor: p.accent,
        headerStyle: { backgroundColor: p.paper },
        headerShadowVisible: false,
        contentStyle: { backgroundColor: p.paper },
      }}>
      {children}
    </Stack>
  );
}
