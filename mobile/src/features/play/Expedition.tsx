import { useQuery } from '@tanstack/react-query';
import { Image } from 'expo-image';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, useWindowDimensions, View } from 'react-native';

import type { Session } from '../../api/types';
import { appAudio } from '../../audio/audio';
import { AgentTag } from '../../components/game';
import { Icon } from '../../components/Icon';
import { Body, Caption, PixelFrame, RetroButton, Screen, ServerNotice, Title, useT } from '../../components/retro';
import { THEMES } from './themes';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';
import type { TurnKind } from '../../state/play';
import { alpha, usePalette } from '../../theme/colors';
import { RetroType } from '../../theme/type';

export function ThemePicker() {
  const app = useApp();
  const play = useObserved(app.play);
  const env = useObserved(app.env);
  const p = usePalette();
  const t = useT();
  const { width } = useWindowDimensions();
  const tracks = useQuery({
    queryKey: ['learning-tracks', env.client.kind, env.prefs.serverURL],
    queryFn: () => env.client.learningTracks(),
    enabled: !env.accessBlock,
  });
  const available = THEMES.filter(theme => tracks.data?.includes(theme.id));
  const wide = width >= 700;
  const side = wide ? 96 : 64;
  return (
    <Screen
      maxWidth={900}
      footer={
        <RetroButton
          title={t(play.isStarting ? 'Starting the expedition' : 'Start expedition')}
          testID="play.start"
          disabled={!available.some(theme => theme.id === play.selectedTheme) || play.isStarting}
          onPress={() => play.selectedTheme && void play.start(play.selectedTheme)}
        />
      }>
      {env.accessBlock ? <ServerNotice message={env.accessBlock} /> : null}
      <Title>{t('Pick a quest')}</Title>
      <Body secondary size="subheadline">
        {t('Each expedition hides one artifact. Photograph objects, earn clues, and learn what it is.')}
      </Body>
      <View style={{ flexDirection: wide ? 'row' : 'column', flexWrap: 'wrap', gap: 14 }}>
        {tracks.isLoading ? <ActivityIndicator /> : null}
        {tracks.isError ? <ServerNotice message={t('Could not load learning tracks')} /> : null}
        {tracks.isSuccess && !available.length ? <Caption>{t('No published learning tracks yet')}</Caption> : null}
        {available.map((theme) => {
          const selected = play.selectedTheme === theme.id;
          return (
            <Pressable
              key={theme.id}
              testID={`theme.${theme.id}`}
              accessibilityRole="button"
              accessibilityState={{ selected }}
              onPress={() => {
                appAudio.play('tap');
                play.set({ selectedTheme: theme.id });
              }}
              style={wide ? { width: '48%' } : undefined}>
              <PixelFrame fill={selected ? alpha(p.mustard, 0.25) : p.surface} stroke={selected ? p.accent : p.ink} padding={12}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: wide ? 104 : undefined }}>
                  <Image source={theme.art} style={{ width: side, height: side }} contentFit="cover" accessible={false} />
                  <View style={{ flex: 1, gap: 4 }}>
                    <Text style={[RetroType.headline, { color: p.ink }]}>{t(theme.title)}</Text>
                    <Text style={[RetroType.subheadline, { color: p.secondary }]}>{t(theme.detail)}</Text>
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
  return <View style={{ paddingHorizontal: 16, paddingVertical: 6, backgroundColor: p.surface, borderBottomWidth: 1, borderColor: p.ink }}>
    <Text style={[RetroType.headline, { color: p.ink }]}>{t('Round {{0}} of {{1}}', { 0: session.round_no, 1: session.max_rounds })}</Text>
    {session.current_clue && <Pressable accessibilityRole="button" accessibilityState={{ expanded }} onPress={() => setExpanded(!expanded)}>
      <Text numberOfLines={expanded ? undefined : 2} style={[RetroType.subheadline, { color: p.ink }]}>
        {t('Clue')} · {session.current_clue.text}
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
  capture: 'The curator is looking…',
  fuse: 'The alchemist is combining…',
  evaluate: 'The assessor is scoring…',
  guess: 'The referee is judging…',
  message: 'The tutor is reading…',
  end: 'Closing the expedition…',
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
