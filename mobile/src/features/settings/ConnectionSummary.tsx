import { Text, View } from 'react-native';

import { Body, ServerNotice, useT } from '../../components/retro';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';
import { usePalette } from '../../theme/colors';
import { RetroType } from '../../theme/type';

export function ConnectionSummary() {
  const app = useApp();
  const env = useObserved(app.env);
  const t = useT();
  const p = usePalette();
  const report = env.connectionReport;
  if (report) {
    const line = (title: string, value: string) => (
      <View key={title} style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Text style={[RetroType.caption, { color: p.secondary }]}>{t(title)}</Text>
        <Text style={[RetroType.label, { color: p.ink }]}>{value}</Text>
      </View>
    );
    return (
      <View style={{ gap: 6 }}>
        {line('Status', report.health.status)}
        {line('API', report.meta.api_version)}
        {line('Time', `${report.milliseconds} ms`)}
        {line('Contract', report.compatible ? t('Compatible') : t('Different major version'))}
      </View>
    );
  }
  if (env.lastConnectionError) return <ServerNotice message={env.lastConnectionError} />;
  return <Body secondary size="subheadline">{t('Not tested yet')}</Body>;
}
