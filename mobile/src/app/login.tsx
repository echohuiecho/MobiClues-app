import { Image } from 'expo-image';
import { Redirect, router } from 'expo-router';
import { useState } from 'react';
import { useWindowDimensions, View } from 'react-native';

import { Body, PixelField, PixelFrame, RetroButton, Screen, ServerNotice, TextButton, Title, useT } from '../components/retro';
import { useApp } from '../state/app';
import { useObserved } from '../state/observable';

/** Name and password sign-in, with a link to choose the server. Ports SignInLanding and LoginView. */
export default function Login() {
  const app = useApp();
  const env = useObserved(app.env);
  const t = useT();
  const { width } = useWindowDimensions();
  const wide = width >= 700;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [signingIn, setSigningIn] = useState(false);

  if (!env.prefs.onboardingComplete) return <Redirect href="/onboarding" />;
  if (env.user) return <Redirect href="/play" />;

  const submit = async () => {
    setSigningIn(true);
    await env.login(email, password);
    setSigningIn(false);
  };

  return (
    <Screen maxWidth={wide ? 680 : 560} contentContainerStyle={{ flexGrow: 1, justifyContent: wide ? 'center' : 'flex-start', paddingTop: wide ? 32 : 64 }}>
      <View style={{ alignItems: 'center', gap: wide ? 18 : 12 }}>
        <Image
          source={require('../../assets/images/AppMark.png')}
          style={{ width: wide ? 240 : 148, height: wide ? 240 : 148 }}
          contentFit="contain"
          accessible={false}
        />
        <Title size="largeTitle" style={{ textAlign: 'center', fontSize: wide ? 48 : 32 }}>
          {t('Welcome to MobiClues!')}
        </Title>
        <Body secondary style={{ textAlign: 'center' }}>
          {t('Constructivist learning in your pocket')}
        </Body>
      </View>
      <PixelFrame padding={wide ? 22 : 14}>
        <View style={{ gap: 12 }}>
          <PixelField
            title={t('Email')}
            value={email}
            onChangeText={setEmail}
            testID="login.email"
            keyboardType="email-address"
            autoComplete="email"
            textContentType="emailAddress"
          />
          <PixelField
            title={t('Password')}
            value={password}
            onChangeText={setPassword}
            secure
            testID="login.password"
            autoComplete="password"
            textContentType="password"
            onSubmitEditing={() => void submit()}
          />
        </View>
      </PixelFrame>
      {env.lastConnectionError ? <ServerNotice message={env.lastConnectionError} /> : null}
      {env.effectiveMock ? <Body secondary size="footnote">{t('Practice mode: any email and password signs in to the mock server.')}</Body> : null}
      <RetroButton title={signingIn ? t('Signing in…') : t('Sign in')} onPress={() => void submit()} disabled={signingIn} testID="login.submit" />
      <View style={{ alignItems: 'center' }}>
        <TextButton title={t('Server')} onPress={() => router.push('/server')} testID="login.server" />
      </View>
    </Screen>
  );
}
