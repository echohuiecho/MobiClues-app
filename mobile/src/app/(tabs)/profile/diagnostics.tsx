import { File, Paths } from 'expo-file-system';
import * as Sharing from 'expo-sharing';
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { RefreshControl, ScrollView, Text, View } from 'react-native';

import type { RequestRecord } from '../../../api/requestLog';
import { Body, Caption, PixelFrame, TextButton, Title, useT } from '../../../components/retro';
import { useApp } from '../../../state/app';
import { usePalette } from '../../../theme/colors';
import { RetroType } from '../../../theme/type';

/** The last 50 requests, exportable as CSV. Ports DiagnosticsView. */
export default function Diagnostics() {
  const app = useApp();
  const p = usePalette();
  const t = useT();
  const [rows, setRows] = useState<RequestRecord[]>([]);
  const [refreshing, setRefreshing] = useState(false);

  const reload = useCallback(() => setRows(app.env.log.recent()), [app]);
  useFocusEffect(reload);

  const exportCSV = async () => {
    const file = new File(Paths.cache, 'mobiclues-requests.csv');
    file.create({ overwrite: true });
    file.write(app.env.log.csv());
    if (await Sharing.isAvailableAsync()) await Sharing.shareAsync(file.uri, { mimeType: 'text/csv' });
  };

  return (
    <ScrollView
      style={{ backgroundColor: p.paper }}
      contentContainerStyle={{ padding: 16, gap: 12, maxWidth: 720, width: '100%', alignSelf: 'center' }}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => {
            setRefreshing(true);
            reload();
            setRefreshing(false);
          }}
        />
      }>
      <TextButton title={t('Export CSV')} onPress={() => void exportCSV()} />
      {rows.length === 0 ? (
        <>
          <Title>{t('No requests yet')}</Title>
          <Body secondary size="subheadline">
            {t('Calls to the server are listed here, up to the last 50.')}
          </Body>
        </>
      ) : (
        rows.map((row) => (
          <PixelFrame key={row.id}>
            <View style={{ gap: 4 }} accessible>
              <Text style={[RetroType.headline, { color: p.ink }]}>{row.endpoint}</Text>
              <Caption>
                {row.status} · {row.clientDurationMs} ms
              </Caption>
              {row.requestId ? (
                <Text selectable style={[RetroType.small, { color: p.secondary }]}>
                  {row.requestId}
                </Text>
              ) : null}
            </View>
          </PixelFrame>
        ))
      )}
    </ScrollView>
  );
}
