import { Image } from 'expo-image';
import { Redirect, router } from 'expo-router';
import { useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';

import { Body, RetroButton, Screen, TextButton, Title, useT } from '../components/retro';
import { useApp } from '../state/app';
import { useObserved } from '../state/observable';
import { alpha, usePalette } from '../theme/colors';

const PAGES = [
  {
    art: require('../../assets/images/ArtOnboardingLook.png'),
    title: 'Look closer',
    message: "Photograph objects around you. The server's agents score them, give clues, and you guess the artifact.",
  },
  {
    art: require('../../assets/images/ArtOnboardingObjects.png'),
    title: 'Objects only',
    message:
      'This phone removes location and camera details before a photo can leave. The server blocks faces and personal information before anything is scored.',
  },
  {
    art: require('../../assets/images/ArtOnboardingConsent.png'),
    title: 'Research consent',
    message:
      'Your expedition can be included in the course study. You can play either way. Declining does not start a research record.',
  },
] as const;

/** Three pages ending in research consent. Ports OnboardingView.swift. */
export default function Onboarding() {
  const app = useApp();
  const env = useObserved(app.env);
  const p = usePalette();
  const t = useT();
  const { width } = useWindowDimensions();
  const [page, setPage] = useState(0);
  const wide = width >= 700;

  if (env.prefs.onboardingComplete) return <Redirect href="/" />;

  const current = PAGES[page];

  const finish = (consent: boolean) => {
    env.setConsent(consent);
    if (env.effectiveMock) void env.authenticate();
    env.finishOnboarding();
    router.replace('/login');
  };

  return (
    <Screen
      maxWidth={560}
      contentContainerStyle={{ flexGrow: 1, justifyContent: 'center' }}
      footer={
        page < 2 ? (
          <RetroButton title={t('Next')} onPress={() => setPage(page + 1)} testID="onboarding.next" />
        ) : (
          <>
            <RetroButton title={t('Accept')} onPress={() => finish(true)} testID="consent.accept" />
            <View style={{ alignItems: 'center' }}>
              <TextButton title={t('Not now')} onPress={() => finish(false)} testID="consent.decline" />
            </View>
          </>
        )
      }>
      <View accessible accessibilityHint={t('Page {{0}} of 3', { 0: page + 1 })} style={{ gap: 16 }}>
        <Image source={current.art} style={{ height: wide ? 280 : 200, width: '100%' }} contentFit="contain" accessible={false} />
        <Title size="largeTitle">{t(current.title)}</Title>
        <Body secondary>{t(current.message)}</Body>
        <View style={{ flexDirection: 'row', gap: 8, justifyContent: 'center' }} importantForAccessibility="no-hide-descendants">
          {PAGES.map((_, index) => (
            <View key={index} style={{ width: index === page ? 20 : 8, height: 8, backgroundColor: index === page ? p.accent : alpha(p.ink, 0.25) }} />
          ))}
        </View>
        <Text />
      </View>
    </Screen>
  );
}
