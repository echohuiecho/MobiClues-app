import { router } from 'expo-router';

import { RetroButton, Screen, useT } from '../components/retro';
import { ServerForm } from '../features/settings/ServerForm';

/** The server sheet opened from sign-in. Ports ServerSetupView. */
export default function ServerSetup() {
  const t = useT();
  return (
    <Screen maxWidth={640} footer={<RetroButton title={t('Done')} onPress={() => router.back()} />}>
      <ServerForm />
    </Screen>
  );
}
