import { useQuery } from '@tanstack/react-query';
import { Image } from 'expo-image';
import { router, Stack, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Alert, Pressable, Text, useWindowDimensions, View } from 'react-native';

import type { Session } from '../../../api/types';
import { appAudio } from '../../../audio/audio';
import { AgentTag, JPEGPreview, RoundProgress } from '../../../components/game';
import { Icon } from '../../../components/Icon';
import { Body, Caption, PixelFrame, RetroButton, Screen, TextButton, ServerNotice, Title, useT } from '../../../components/retro';
import { CaptureFlow } from '../../../features/play/CaptureFlow';
import { DIFFICULTY_TITLE, THEMES } from '../../../features/play/themes';
import { WaitingPhotoSheet } from '../../../features/play/WaitingPhotoSheet';
import { useApp } from '../../../state/app';
import { useObserved } from '../../../state/observable';
import type { TurnKind } from '../../../state/play';
import { alpha, usePalette } from '../../../theme/colors';
import { RetroType } from '../../../theme/type';

/** Theme picker, or the open expedition. Ports PlayHomeView.swift. */
export default function PlayHome() {
  const app = useApp();
  const play = useObserved(app.play);
  const p = usePalette();
  const t = useT();
  const [showWaiting, setShowWaiting] = useState(false);

  useFocusEffect(
    useCallback(() => {
      app.play.refreshOutbox();
      void app.play.restoreActiveSession();
    }, [app]),
  );

  const session = play.session?.status === 'active' ? play.session : null;

  return (
    <>
      <Stack.Screen
        options={{
          headerRight: session
            ? () => (
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel={t('Expedition actions')}
                  hitSlop={10}
                  onPress={() =>
                    Alert.alert(t('Expedition actions'), undefined, [
                      { text: t('Clue journal'), onPress: () => router.push('/journal') },
                      ...(session.learning ? [] : [{ text: t('End expedition'), style: 'destructive' as const, onPress: () => !play.sendsArePaused && play.end() }]),
                      { text: t('Cancel'), style: 'cancel' },
                    ])
                  }>
                  <Icon name="more" color={p.accent} size={24} />
                </Pressable>
              )
            : undefined,
        }}
      />
      {session ? <ActiveExpedition session={session} onShowWaiting={() => setShowWaiting(true)} /> : <ThemePicker />}
      {play.isStarting ? (
        <View style={{ position: 'absolute', inset: 0, alignItems: 'center', justifyContent: 'center' }} pointerEvents="none">
          <PixelFrame>
            <View style={{ flexDirection: 'row', gap: 10, alignItems: 'center' }}>
              <ActivityIndicator />
              <Body>{t('Starting the expedition')}</Body>
            </View>
          </PixelFrame>
        </View>
      ) : null}
      <CaptureFlow />
      <WaitingPhotoSheet visible={showWaiting} onClose={() => setShowWaiting(false)} />
    </>
  );
}

function ThemePicker() {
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
          title={t('Start expedition')}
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

function ActiveExpedition({ session, onShowWaiting }: { session: Session; onShowWaiting: () => void }) {
  const app = useApp();
  const play = useObserved(app.play);
  const env = useObserved(app.env);
  const p = usePalette();
  const t = useT();
  return (
    <Screen
      footer={session.learning?.phase === 'opening_probes' ? <RetroButton title={t('Answer the opening questions')} onPress={() => router.push('/chat')} /> : session.learning?.phase === 'final_submission' ? <RetroButton title={t('Select a final item')} onPress={() => router.push('/inventory')} /> : <RetroButton title={t('Photograph an object')} testID="play.capture" disabled={play.sendsArePaused || (session.learning?.photos ?? 0) >= 5} onPress={() => play.beginCapture()} />}>
      {env.accessBlock ? <ServerNotice message={env.accessBlock} /> : null}
      <RoundHUD session={session} />
      {session.learning?.phase === 'discovery' && session.round_no === 1 && session.learning.photos < 2 &&
        <Caption>{t('Photograph two objects this round. Accepted {{0}} of 2.', { 0: session.learning.photos })}</Caption>}
      {session.learning?.phase === 'discovery' && session.round_no === 2 && !session.learning.fusions &&
        <TextButton title={t('Fuse two items in Inventory')} onPress={() => router.push('/inventory')} />}
      {session.learning?.phase === 'discovery' && <TextButton title={t('Discuss the latest clue')} onPress={() => router.push('/chat')} />}
      {play.outboxPending ? (
        <Pressable accessibilityRole="button" accessibilityHint={t('Shows the photo that has not reached the server')} onPress={onShowWaiting}>
          <PixelFrame fill={alpha(p.mustard, 0.25)}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
              {play.waitingPhotoUri ? (
                <View style={{ width: 72 }}>
                  <JPEGPreview uri={play.waitingPhotoUri} height={72} />
                </View>
              ) : null}
              <View style={{ flex: 1, gap: 4 }}>
                <Text style={[RetroType.headline, { color: p.ink }]}>{t('A photo is waiting to be sent.')}</Text>
                <Body secondary size="subheadline">
                  {t('Tap to see it, send it, or remove it.')}
                </Body>
              </View>
            </View>
          </PixelFrame>
        </Pressable>
      ) : null}
      {play.phase.kind === 'working' ? <TurnProgress kind={play.phase.turn} startedAt={play.phase.startedAt} /> : null}
    </Screen>
  );
}

export function RoundHUD({ session }: { session: Session }) {
  const p = usePalette();
  const t = useT();
  return (
    <PixelFrame>
      <View style={{ gap: 12 }}>
        <RoundProgress round={session.round_no} maxRounds={session.max_rounds} clueLevel={session.clue_level} />
        {session.current_clue ? (
          <View style={{ gap: 4 }}>
            <View style={{ flexDirection: 'row', gap: 6, alignItems: 'center' }}>
              <Icon name="scroll" color={p.teal} size={14} />
              <Text style={[RetroType.caption, { color: p.teal }]}>{t('Clue')}</Text>
            </View>
            <Text style={{ fontSize: 20, color: p.ink }}>{session.current_clue.text}</Text>
          </View>
        ) : null}
        <Text style={[RetroType.pixel(15), { color: p.secondary }]}>
          {session.best_aggregate != null ? t('Best score {{0}}', { 0: session.best_aggregate.toFixed(1) }) : t('No score yet')}
        </Text>
        {session.theme || session.difficulty ? (
          <View style={{ flexDirection: 'row', gap: 8, alignItems: 'center' }}>
            {session.difficulty ? (
              <View style={{ paddingHorizontal: 6, paddingVertical: 2, borderWidth: 2, borderColor: p.ink, backgroundColor: alpha(p.mustard, 0.25) }}>
                <Text style={[RetroType.caption, { color: p.ink }]}>{t(DIFFICULTY_TITLE[session.difficulty])}</Text>
              </View>
            ) : null}
            {session.theme ? <Caption>{session.theme}</Caption> : null}
          </View>
        ) : null}
      </View>
    </PixelFrame>
  );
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
