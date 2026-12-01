import { Stack } from 'expo-router';

import { TabStack } from '../../../features/stack';
import { useTranslation } from '../../../i18n';

export default function ProfileStack() {
  const { t } = useTranslation();
  return (
    <TabStack>
      <Stack.Screen name="index" options={{ title: t('Profile') }} />
      <Stack.Screen name="settings" options={{ title: t('Settings') }} />
      <Stack.Screen name="learning-tracks" options={{ title: t('Learning tracks') }} />
      <Stack.Screen name="connection" options={{ title: t('Connection') }} />
      <Stack.Screen name="diagnostics" options={{ title: t('Diagnostics') }} />
      <Stack.Screen name="trades" options={{ title: t('Trades') }} />
      <Stack.Screen name="admin/index" options={{ title: t('Artifacts') }} />
      <Stack.Screen name="admin/new" options={{ title: t('New artifact') }} />
      <Stack.Screen name="admin/[id]" options={{ title: t('Artifact') }} />
    </TabStack>
  );
}
