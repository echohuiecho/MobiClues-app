import { Redirect } from 'expo-router';
import { NativeTabs } from 'expo-router/native-tabs';
import { useEffect } from 'react';
import { AppState } from 'react-native';

import { useTranslation } from '../../i18n';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';
import { usePalette } from '../../theme/colors';

/** The four tabs, behind the onboarding and sign-in gates. Mirrors RootView.tabs. */
export default function TabsLayout() {
  const app = useApp();
  const env = useObserved(app.env);
  const trades = useObserved(app.trades);
  const p = usePalette();
  const { t } = useTranslation();
  const signedIn = env.user !== null;
  const reachable = env.canReachServer;

  // Poll trades every 15 s while the app is in front, like `.task(id: pollsTrades)`.
  useEffect(() => {
    if (!signedIn || !reachable) return;
    let timer: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      void app.trades.reload();
      timer = setInterval(() => void app.trades.reload(), 15_000);
    };
    const stop = () => {
      if (timer) clearInterval(timer);
      timer = null;
    };
    start();
    const subscription = AppState.addEventListener('change', (state) => {
      stop();
      if (state === 'active') start();
    });
    return () => {
      stop();
      subscription.remove();
    };
  }, [app, signedIn, reachable]);

  if (!env.prefs.onboardingComplete) return <Redirect href="/onboarding" />;
  if (!signedIn) return <Redirect href="/login" />;

  const incoming = trades.incomingCount;

  return (
    <NativeTabs tintColor={p.accent} backgroundColor={p.paper}>
      <NativeTabs.Trigger name="play">
        <NativeTabs.Trigger.Icon sf="camera.viewfinder" md="center_focus_strong" />
        <NativeTabs.Trigger.Label>{t('Play')}</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="inventory">
        <NativeTabs.Trigger.Icon sf="square.grid.2x2" md="grid_view" />
        <NativeTabs.Trigger.Label>{t('Inventory')}</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="chat">
        <NativeTabs.Trigger.Icon sf="bubble.left.and.bubble.right" md="forum" />
        <NativeTabs.Trigger.Label>{t('Chat')}</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="profile">
        <NativeTabs.Trigger.Icon sf="person.crop.circle" md="account_circle" />
        <NativeTabs.Trigger.Label>{t('Profile')}</NativeTabs.Trigger.Label>
        {incoming > 0 ? <NativeTabs.Trigger.Badge>{String(incoming)}</NativeTabs.Trigger.Badge> : null}
      </NativeTabs.Trigger>
    </NativeTabs>
  );
}
