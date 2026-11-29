import * as Clipboard from 'expo-clipboard';
import { useState } from 'react';
import { Text, View } from 'react-native';

import { Caption, TextButton, useT } from '../../components/retro';
import { usePalette } from '../../theme/colors';

export function FriendCodeLine({ code }: { code: string }) {
  const p = usePalette();
  const t = useT();
  const [copied, setCopied] = useState(false);
  return (
    <View style={{ gap: 6 }}>
      <Caption>{t('Friend code')}</Caption>
      <Text selectable style={{ fontSize: 22, fontWeight: '600', fontFamily: 'monospace', color: p.ink }}>
        {code}
      </Text>
      <TextButton
        title={copied ? t('Copied') : t('Copy code')}
        onPress={async () => {
          await Clipboard.setStringAsync(code);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        }}
      />
    </View>
  );
}
