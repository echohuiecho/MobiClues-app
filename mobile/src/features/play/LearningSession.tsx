import { useQuery } from '@tanstack/react-query';
import { Image } from 'expo-image';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, useWindowDimensions, View } from 'react-native';

import type { Session } from '../../api/types';
import { appAudio } from '../../audio/audio';
import { AgentTag } from '../../components/game';
import { Icon } from '../../components/Icon';
import { Body, Caption, PixelFrame, RetroButton, Screen, ServerNotice, Title, useT } from '../../components/retro';
import { LEARNING_TRACKS } from './tracks';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';
import type { TurnKind } from '../../state/play';
import { alpha, usePalette } from '../../theme/colors';
import { RetroType } from '../../theme/type';

export function TrackPicker({ onStarted }: { onStarted: () => void }) {
  const app = useApp();
  const play = useObserved(app.play);
  const env = useObserved(app.env);
  const p = usePalette();
  const t = useT();
  const { width, fontScale } = useWindowDimensions();
  const tracks = useQuery({
    queryKey: ['learning-tracks', env.client.kind, env.prefs.serverURL],
    queryFn: () => env.client.learningTracks(),
    enabled: !env.accessBlock,
  });
  const available = (tracks.data ?? []).map(id => LEARNING_TRACKS.find(track => track.id === id) ?? { id, title: id, detail: '', art: undefined });
  const selectedTrack = available.length === 1 ? available[0] : available.find(track => track.id === play.selectedTrack);
  const wide = width >= 700;
  const stacked = width / fontScale < 340;
  const side = wide ? 96 : 64;
  return (
    <Screen
      maxWidth={900}
      footer={
        <RetroButton
          title={t(play.isStarting ? 'Starting the learning session' : 'Start learning session')}
          testID="play.start"
          disabled={!selectedTrack || play.isStarting || tracks.isError || !!env.accessBlock}
          onPress={async () => { if (selectedTrack && await play.start(selectedTrack.id)) onStarted(); }}
        />
      }>
      {env.accessBlock ? <ServerNotice message={env.accessBlock} /> : null}
      <Title>{t('Choose a learning track')}</Title>
      <Body secondary size="subheadline">
        {t('Each learning session begins with a riddle. Create and fuse items, then discuss their relevance scores with the tutor.')}
      </Body>
      <View style={{ flexDirection: wide ? 'row' : 'column', flexWrap: wide ? 'wrap' : 'nowrap', width: '100%', gap: 14 }}>
        {tracks.isLoading ? <ActivityIndicator /> : null}
        {tracks.isError ? <ServerNotice message={t('Could not load learning tracks')} /> : null}
        {tracks.isSuccess && !available.length ? <Caption>{t('No published learning tracks yet')}</Caption> : null}
        {available.map((track) => {
          const selected = selectedTrack?.id === track.id;
          return (
            <Pressable
              key={track.id}
              testID={`theme.${track.id}`}
              accessibilityRole="button"
              accessibilityState={{ selected }}
              onPress={() => {
                appAudio.play('tap');
                play.set({ selectedTrack: track.id });
              }}
              style={{ width: wide ? '48%' : '100%', minWidth: 0 }}>
              <PixelFrame fill={selected ? alpha(p.mustard, 0.25) : p.surface} stroke={selected ? p.accent : p.ink} padding={12}>
                <View style={{ flexDirection: stacked ? 'column' : 'row', alignItems: stacked ? 'flex-start' : 'center', gap: 12 }}>
                  {track.art != null && <Image source={track.art} style={{ width: side, height: side }} contentFit="cover" accessible={false} />}
                  <View style={{ flex: stacked ? undefined : 1, minWidth: 0, maxWidth: '100%', gap: 4 }}>
                    <Text style={[RetroType.headline, { color: p.ink }]}>{t(track.title)}</Text>
                    {!!track.detail && <Text style={[RetroType.subheadline, { color: p.secondary }]}>{t(track.detail)}</Text>}
                  </View>
                  {selected ? <Icon name="checked" color={p.accent} size={26} /> : null}
                </View>
              </PixelFrame>
            </Pressable>
          );
        })}
      </View>
    </Screen>
  );
}

export function RoundHUD({ session }: { session: Session }) {
  const p = usePalette();
  const t = useT();
  const [expanded, setExpanded] = useState(false);
  const openingRiddle = session.round_no === 1 && session.learning?.photos === 0 && session.learning.fusions === 0;
  return <View style={{ paddingHorizontal: 16, paddingVertical: 6, backgroundColor: p.surface, borderBottomWidth: 1, borderColor: p.ink }}>
    <Text style={[RetroType.headline, { color: p.ink }]}>{t('Round {{0}} of {{1}}', { 0: session.round_no, 1: session.max_rounds })}</Text>
    {session.current_clue && <Pressable accessibilityRole="button" accessibilityState={{ expanded }} onPress={() => setExpanded(!expanded)}>
      <Text numberOfLines={expanded ? undefined : 2} style={[RetroType.subheadline, { color: p.ink }]}>
        {t(openingRiddle ? 'Opening riddle' : 'Clue')} · {session.current_clue.text}
      </Text>
    </Pressable>}
  </View>;
}

const TURN_AGENT = {
  capture: 'curator',
  fuse: 'alchemist',
  evaluate: 'assessor',
  guess: 'referee',
  message: 'tutor',
  end: 'guardian',
} as const;

const TURN_TITLE: Record<TurnKind, string> = {
  capture: 'Creating item from photo…',
  fuse: 'Fusing items…',
  evaluate: 'Scoring item relevance…',
  guess: 'Checking your guess…',
  message: 'Preparing the tutor’s reply…',
  end: 'Closing the session…',
};

export function TurnProgress({ kind, startedAt }: { kind: TurnKind; startedAt: number }) {
  const p = usePalette();
  const t = useT();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000));
  return (
    <PixelFrame>
      <View style={{ gap: 8 }} accessible accessibilityLabel={t(TURN_TITLE[kind])}>
        <View style={{ flexDirection: 'row', alignItems: 'center' }}>
          <View style={{ flex: 1 }}>
            <AgentTag agent={TURN_AGENT[kind]} />
          </View>
          <Caption style={{ fontVariant: ['tabular-nums'] }}>{t('{{0}} seconds', { 0: seconds })}</Caption>
        </View>
        <ActivityIndicator color={p.accent} style={{ alignSelf: 'flex-start' }} />
        <Body>{t(TURN_TITLE[kind])}</Body>
      </View>
    </PixelFrame>
  );
}
