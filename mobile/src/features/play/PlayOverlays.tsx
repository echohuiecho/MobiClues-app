import * as Haptics from 'expo-haptics';
import { router } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Alert, AppState, Linking, Text, View } from 'react-native';
import Animated, { FadeIn, ZoomIn } from 'react-native-reanimated';

import type { Reveal, Tier, TurnResult } from '../../api/types';
import { appAudio } from '../../audio/audio';
import { ItemArtwork, MessageRow, ScoreBars, ScorePartLines, TierBadge } from '../../components/game';
import { Icon } from '../../components/Icon';
import { Body, Caption, RetroButton, TextButton, Title, useT } from '../../components/retro';
import { Sheet } from '../../components/Sheet';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';
import { usePalette } from '../../theme/colors';
import { RetroType } from '../../theme/type';
import { DIFFICULTY_TITLE } from './themes';

/** Delays a modal so it never presents while another one is still dismissing (iOS refuses that). */
function useSettled(value: boolean, delayMs = 450): boolean {
  const [settled, setSettled] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), value ? delayMs : 0);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return value && settled;
}

function tierHaptic(tier: Tier | undefined) {
  switch (tier) {
    case 'R':
      return Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
    case 'SR':
      return Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
    case 'SSR':
      return Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Rigid);
    case 'UR':
      return Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Heavy);
    default:
      return Haptics.selectionAsync();
  }
}

/**
 * Everything RootView.swift attaches to the window: the turn sheet, fusion and reveal covers,
 * the failure alert, the resend prompt, background music, and haptics.
 */
export function PlayOverlays() {
  const app = useApp();
  const play = useObserved(app.play);
  const env = useObserved(app.env);
  const t = useT();

  // Music plays in the foreground once onboarding is done.
  useEffect(() => {
    const refresh = () => appAudio.setMusicActive(env.prefs.onboardingComplete && AppState.currentState === 'active');
    refresh();
    const subscription = AppState.addEventListener('change', refresh);
    return () => subscription.remove();
  }, [env.prefs.onboardingComplete]);

  useEffect(() => {
    appAudio.configure(env.prefs.soundEffects, env.prefs.music);
  }, [env.prefs.soundEffects, env.prefs.music]);

  // Haptics, like the `.sensoryFeedback` modifiers.
  const phase = play.phase;
  useEffect(() => {
    if (phase.kind === 'working' && phase.turn === 'capture') void Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
  }, [phase]);
  useEffect(() => {
    if (play.turnResult?.item?.score) void tierHaptic(play.turnResult.item.score.tier);
    else if (play.turnResult?.clue) void Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
  }, [play.turnResult]);
  useEffect(() => {
    if (play.winningTurn) void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
  }, [play.winningTurn]);
  useEffect(() => {
    if (play.fusionResult?.item) void Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Heavy);
  }, [play.fusionResult]);

  // The journal opens as its own modal route.
  useEffect(() => {
    if (play.showJournal) {
      play.set({ showJournal: false });
      router.push('/journal');
    }
  }, [play, play.showJournal]);

  // Failure alert with the recovery action the problem code asks for.
  const shownPhase = useRef<object | null>(null);
  useEffect(() => {
    if (shownPhase.current === phase) return;
    shownPhase.current = phase;
    if (phase.kind === 'failed') {
      const error = phase.error;
      const buttons: { text: string; style?: 'cancel' | 'destructive'; onPress?: () => void }[] = [];
      if (error.action.kind === 'retrySameKey') buttons.push({ text: t('Try again'), onPress: () => play.retryLast() });
      if (error.action.kind === 'offerMockMode') {
        buttons.push({ text: t('Practice with the mock server'), onPress: () => void env.setUseMock(true) });
      }
      if (error.action.kind === 'showReveal') buttons.push({ text: t('Open the journal'), onPress: () => router.push('/journal') });
      buttons.push({ text: t('OK'), style: 'cancel', onPress: () => play.dismissFailure() });
      const title = error.message ? t('MobiClues') : t('Something went wrong');
      const details = error.requestId && error.action.kind === 'showDetails' ? `\n\n${error.requestId}` : '';
      Alert.alert(title, `${error.message}${details}`, buttons, { cancelable: true, onDismiss: () => play.dismissFailure() });
    } else if (phase.kind === 'needsResubmit') {
      Alert.alert(phase.message, undefined, [
        { text: t('Send it'), onPress: () => play.retryLast() },
        { text: t('Not now'), style: 'cancel', onPress: () => play.dismissFailure() },
      ]);
    }
  }, [phase, play, env, t]);

  useEffect(() => {
    if (play.guessNote) {
      Alert.alert(t('Guess'), play.guessNote, [{ text: t('OK'), onPress: () => play.set({ guessNote: null }) }], {
        onDismiss: () => play.set({ guessNote: null }),
      });
    }
  }, [play, play.guessNote, t]);

  const noCapture = play.captureStep === null;
  const showResult = useSettled(play.turnResult !== null && noCapture);
  const showFusion = useSettled(play.fusionResult?.item != null);
  const showCover = useSettled((play.artifactReveal !== null || play.winningTurn !== null) && noCapture);

  return (
    <>
      {play.turnResult ? (
        <TurnResultSheet visible={showResult} result={play.turnResult} onDone={() => play.set({ turnResult: null })} />
      ) : null}
      {play.fusionResult?.item ? (
        <FusionReveal visible={showFusion} result={play.fusionResult} onDone={() => play.set({ fusionResult: null })} />
      ) : null}
      <Sheet
        visible={showCover}
        fullScreen
        title={play.artifactReveal ? t('The artifact') : ''}
        onClose={play.artifactReveal ? () => play.set({ artifactReveal: null }) : undefined}
        trailing={play.artifactReveal ? <TextButton title={t('Done')} onPress={() => play.set({ artifactReveal: null })} /> : null}
        footer={
          !play.artifactReveal && play.winningTurn ? (
            <RetroButton
              title={t('See the artifact')}
              busy={play.isOpeningReveal}
              disabled={play.isOpeningReveal}
              testID="win.continue"
              onPress={() => void play.acknowledgeWin()}
            />
          ) : undefined
        }>
        {play.artifactReveal ? <RevealContent reveal={play.artifactReveal} /> : play.winningTurn ? <WinContent result={play.winningTurn} /> : null}
      </Sheet>
    </>
  );
}

function StagedScores({ result }: { result: TurnResult }) {
  const [stage, setStage] = useState(1);
  useEffect(() => {
    const a = setTimeout(() => setStage(2), 350);
    const b = setTimeout(() => setStage(3), 700);
    return () => {
      clearTimeout(a);
      clearTimeout(b);
    };
  }, [result.turn_id]);
  const score = result.item?.score;
  if (!score) return null;
  return (
    <>
      {stage >= 2 ? (
        <Animated.View entering={FadeIn}>
          <TierBadge tier={score.tier} />
        </Animated.View>
      ) : null}
      {stage >= 3 ? <ScoreBars score={score} /> : null}
    </>
  );
}

function TurnResultSheet({ visible, result, onDone }: { visible: boolean; result: TurnResult; onDone: () => void }) {
  const t = useT();
  const item = result.item;
  return (
    <Sheet visible={visible} title={t('This turn')} onClose={onDone} trailing={<TextButton title={t('Done')} onPress={onDone} />}>
      {item ? (
        <>
          <ItemArtwork path={item.image_url} height={220} interactive />
          <Title>{item.title}</Title>
          <StagedScores result={result} />
          <ScorePartLines parts={item.score_parts} />
          <Body>{item.description}</Body>
          {item.materials.length > 0 ? <Body secondary>{item.materials.join(', ')}</Body> : null}
        </>
      ) : null}
      {result.clue ? (
        <View style={{ gap: 4 }}>
          <Title size="headline">{t('Clue')}</Title>
          <Body>{result.clue.text}</Body>
          <Caption>{t('Level {{0}} · {{1}}', { 0: result.clue.level, 1: result.clue.dimension })}</Caption>
        </View>
      ) : null}
      {result.messages.length > 0 ? (
        <View style={{ gap: 12 }}>
          <Title size="headline">{t('Agents')}</Title>
          {result.messages.map((message) => (
            <MessageRow key={message.id} message={message} />
          ))}
        </View>
      ) : null}
    </Sheet>
  );
}

function FusionReveal({ visible, result, onDone }: { visible: boolean; result: TurnResult; onDone: () => void }) {
  const t = useT();
  const item = result.item!;
  return (
    <Sheet
      visible={visible}
      fullScreen
      title={t('Fusion')}
      onClose={onDone}
      trailing={<TextButton title={t('Done')} onPress={onDone} />}
      footer={<RetroButton title={t('Keep going')} onPress={onDone} />}>
      <Animated.View entering={ZoomIn.springify()}>
        <ItemArtwork path={item.image_url} height={240} interactive />
      </Animated.View>
      <Title size="largeTitle" style={{ textAlign: 'center' }}>
        {item.title}
      </Title>
      <Body secondary style={{ textAlign: 'center' }}>
        {item.description}
      </Body>
      {item.materials.length > 0 ? <Body style={{ textAlign: 'center' }}>{item.materials.join(', ')}</Body> : null}
      <Body size="subheadline" style={{ textAlign: 'center' }}>
        {t('Parents stay in your inventory.')}
      </Body>
      <StagedScores result={result} />
    </Sheet>
  );
}

function WinContent({ result }: { result: TurnResult }) {
  const p = usePalette();
  const t = useT();
  return (
    <View style={{ alignItems: 'center', gap: 16 }}>
      <Animated.View entering={ZoomIn.springify()}>
        <Icon name="trophy" color={p.mustard} size={56} />
      </Animated.View>
      <Title testID="win.title">{t('Congratulations')}</Title>
      <Body>{t('You found the artifact.')}</Body>
      {result.item ? (
        <View style={{ alignSelf: 'stretch', gap: 12 }}>
          <ItemArtwork path={result.item.image_url} height={200} />
          <Text style={[RetroType.headline, { color: p.ink }]}>{result.item.title}</Text>
          {result.item.score ? <TierBadge tier={result.item.score.tier} /> : null}
        </View>
      ) : null}
    </View>
  );
}

function RevealContent({ reveal }: { reveal: Reveal }) {
  const t = useT();
  const p = usePalette();
  const artifact = reveal.artifact;
  return (
    <>
      <ItemArtwork path={artifact.image_url} height={240} interactive />
      <Text style={{ fontSize: 32, fontWeight: '700', color: p.ink }} testID="reveal.name">
        {artifact.name}
      </Text>
      <Body secondary>{artifact.difficulty ? `${t(DIFFICULTY_TITLE[artifact.difficulty])} · ${artifact.theme}` : artifact.theme}</Body>
      <Body>{artifact.summary}</Body>
      {reveal.reflection_prompt && <Body>{reveal.reflection_prompt}</Body>}
      <Body>{t('Rounds used: {{0}}', { 0: reveal.rounds_used })}</Body>
      {reveal.best_item ? <Body>{t('Best item: {{0}}', { 0: reveal.best_item.title })}</Body> : null}
      {artifact.sources.length > 0 ? (
        <View style={{ gap: 4 }}>
          <Title size="headline">{t('Sources')}</Title>
          {artifact.sources.map((source) => (
            <TextButton key={source.url} title={source.title} onPress={() => void Linking.openURL(source.url)} />
          ))}
        </View>
      ) : null}
    </>
  );
}
