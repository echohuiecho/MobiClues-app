import { useState } from 'react';
import { View } from 'react-native';

import { Body, Caption, PixelField, RetroButton, TextButton, Toggle, useT } from '../../components/retro';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';
import { ConnectionSummary } from './ConnectionSummary';

/**
 * Type the server address. Bonjour discovery is gone (ServerDiscovery.swift has no Expo equivalent);
 * a Tailscale name or LAN address goes here instead.
 */
export function ServerForm({ showTest = true }: { showTest?: boolean }) {
  const app = useApp();
  const env = useObserved(app.env);
  const t = useT();
  const [connecting, setConnecting] = useState(false);
  const [testing, setTesting] = useState(false);
  return (
    <View style={{ gap: 12 }}>
      <PixelField
        title={t('Server address')}
        placeholder="http://192.168.1.20:8000"
        value={env.prefs.serverURL}
        onChangeText={(text) => env.saveServerURL(text)}
        keyboardType="url"
        testID="server.address"
      />
      <Caption>{t('Use the address of the computer running the MobiClues server, or its Tailscale name.')}</Caption>
      <RetroButton
        title={connecting ? t('Connecting…') : t('Connect')}
        disabled={connecting || env.launch.forceMock}
        onPress={async () => {
          setConnecting(true);
          await env.connect();
          setConnecting(false);
        }}
      />
      <Toggle
        label={t('Practice with the mock server')}
        value={env.effectiveMock}
        disabled={env.launch.forceMock}
        onValueChange={(enabled) => void env.setUseMock(enabled)}
      />
      {env.launch.forceMock ? <Body secondary size="footnote">{t('This build was started with EXPO_PUBLIC_FORCE_MOCK=1.')}</Body> : null}
      {showTest ? (
        <TextButton
          title={testing ? t('Testing…') : t('Test connection')}
          disabled={testing}
          onPress={async () => {
            setTesting(true);
            await env.testConnection();
            setTesting(false);
          }}
        />
      ) : null}
      <ConnectionSummary />
    </View>
  );
}
