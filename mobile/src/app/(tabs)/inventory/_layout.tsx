import { Stack } from 'expo-router';

import { TabStack } from '../../../features/stack';
import { useTranslation } from '../../../i18n';

export default function InventoryStack() {
  const { t } = useTranslation();
  return (
    <TabStack>
      <Stack.Screen name="index" options={{ title: t('Inventory') }} />
      <Stack.Screen name="[id]" options={{ title: t('Item') }} />
    </TabStack>
  );
}
