import { useState } from 'react';
import { View } from 'react-native';

import { Body, PixelFrame, RetroButton, Screen, Title, useT } from '../../../components/retro';
import { ConnectionSummary } from '../../../features/settings/ConnectionSummary';
import { useApp } from '../../../state/app';

/** Health, API version, and round-trip time. Ports ConnectionTestView (without Bonjour). */
export default function Connection() {
  const app = useApp();
  const t = useT();
  const [testing, setTesting] = useState(false);
  return (
    <Screen>
      <PixelFrame>
        <View style={{ gap: 12 }}>
          <ConnectionSummary />
          <RetroButton
            title={testing ? t('Testing…') : t('Test connection')}
            disabled={testing}
            onPress={async () => {
              setTesting(true);
              await app.env.testConnection();
              setTesting(false);
            }}
          />
        </View>
      </PixelFrame>
      <PixelFrame>
        <View style={{ gap: 8 }}>
          <Title size="headline">{t('Finding the server')}</Title>
          <Body secondary size="subheadline">
            {t(
              'Campus Wi-Fi often blocks phones from reaching each other. Run Tailscale on the server and this phone, then use the https://<computer>.ts.net address from `tailscale serve 8000`.',
            )}
          </Body>
        </View>
      </PixelFrame>
    </Screen>
  );
}
