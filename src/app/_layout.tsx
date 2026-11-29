import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useFonts } from 'expo-font';
import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useCallback, useEffect, useState } from 'react';
import { useColorScheme, View } from 'react-native';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { describeError } from '../api/problem';
import { Body, RetroButton, Title } from '../components/retro';
import { PlayOverlays } from '../features/play/PlayOverlays';
import { useTranslation } from '../i18n';
import { AppProvider, bootApp, type AppModel } from '../state/app';
import { palettes } from '../theme/colors';
import { PIXEL_FONT } from '../theme/type';

void SplashScreen.preventAutoHideAsync();

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 10_000 } } });

export default function RootLayout() {
  const scheme = useColorScheme();
  const palette = palettes[scheme === 'dark' ? 'dark' : 'light'];
  const { t } = useTranslation();
  const [fontsLoaded] = useFonts({ [PIXEL_FONT]: require('../../assets/fonts/PixelifySans.ttf') });
  const [app, setApp] = useState<AppModel | null>(null);
  const [startupError, setStartupError] = useState<string | null>(null);

  const boot = useCallback(() => {
    bootApp()
      .then((booted) => {
        setStartupError(null);
        setApp(booted);
      })
      .catch((error: unknown) => {
        if (__DEV__) console.error(error);
        setStartupError(describeError(error));
      });
  }, []);

  useEffect(boot, [boot]);

  const ready = fontsLoaded && (app !== null || startupError !== null);
  useEffect(() => {
    if (ready) void SplashScreen.hideAsync();
  }, [ready]);

  const navigationTheme = {
    ...(scheme === 'dark' ? DarkTheme : DefaultTheme),
    colors: {
      ...(scheme === 'dark' ? DarkTheme : DefaultTheme).colors,
      primary: palette.accent,
      background: palette.paper,
      card: palette.paper,
      text: palette.ink,
      border: palette.ink,
    },
  };

  if (!ready) return null;

  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SafeAreaProvider>
        <ThemeProvider value={navigationTheme}>
          <StatusBar style="auto" />
          {app ? (
            <QueryClientProvider client={queryClient}>
              <AppProvider app={app}>
                <Stack
                  screenOptions={{
                    headerTitleStyle: { fontFamily: PIXEL_FONT, color: palette.ink },
                    headerTintColor: palette.accent,
                    headerStyle: { backgroundColor: palette.paper },
                    contentStyle: { backgroundColor: palette.paper },
                  }}>
                  <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
                  <Stack.Screen name="onboarding" options={{ headerShown: false, gestureEnabled: false }} />
                  <Stack.Screen name="login" options={{ headerShown: false, gestureEnabled: false }} />
                  <Stack.Screen name="journal" options={{ presentation: 'modal', title: t('Clue journal') }} />
                  <Stack.Screen name="server" options={{ presentation: 'modal', title: t('Choose a server') }} />
                </Stack>
                <PlayOverlays />
              </AppProvider>
            </QueryClientProvider>
          ) : (
            <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24, gap: 16, backgroundColor: palette.paper }}>
              <Title>{t("MobiClues couldn't open")}</Title>
              <Body secondary>{startupError}</Body>
              <RetroButton title={t('Try again')} onPress={boot} compact />
            </View>
          )}
        </ThemeProvider>
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}
