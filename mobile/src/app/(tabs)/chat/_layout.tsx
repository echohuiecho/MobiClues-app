import { Stack } from 'expo-router';

import { TabStack } from '../../../features/stack';
import { useTranslation } from '../../../i18n';

export default function ChatStack() {
  const { t } = useTranslation();
  return (
    <TabStack>
      <Stack.Screen name="index" options={{ title: t('Chat') }} />
    </TabStack>
  );
}
