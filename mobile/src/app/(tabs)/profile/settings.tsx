import { View } from 'react-native';

import { Caption, PixelDestination, PixelFrame, RetroButton, Screen, Segmented, Title, Toggle, useT } from '../../../components/retro';
import { FriendCodeLine } from '../../../features/settings/FriendCode';
import { ServerForm } from '../../../features/settings/ServerForm';
import { setLanguage, type Language } from '../../../i18n';
import { isAdmin } from '../../../api/types';
import { useApp } from '../../../state/app';
import { useObserved } from '../../../state/observable';
import { usePalette } from '../../../theme/colors';

/** Account, audio, language, and server. Ports SettingsView. */
export default function Settings() {
  const app = useApp();
  const env = useObserved(app.env);
  const p = usePalette();
  const t = useT();
  const user = env.user;
  const language = (env.prefs.language ?? 'system') as Language | 'system';

  return (
    <Screen>
      {user ? (
        <>
          <PixelFrame>
            <View style={{ gap: 8 }}>
              <Caption>{isAdmin(user) ? t('Admin') : t('Learner')}</Caption>
              <FriendCodeLine code={user.friend_code} />
              <Caption>{t('Share this code to trade.')}</Caption>
            </View>
          </PixelFrame>
          <RetroButton title={t('Sign out')} fill={p.ink} labelColor={p.paper} onPress={() => void app.signOut()} testID="settings.signOut" />
        </>
      ) : null}
      {user && isAdmin(user) && <PixelFrame>
        <View style={{ gap: 12 }}>
          <Title size="headline">{t('Educator tools')}</Title>
          <Toggle label={t('Show teaching annotations')} value={env.showTeachingAnnotations} onValueChange={value => env.setTeachingAnnotations(value)} />
          <PixelDestination title={t('Learning tracks')} icon="book" href="/profile/learning-tracks" />
        </View>
      </PixelFrame>}
      <PixelFrame>
        <View style={{ gap: 12 }}>
          <Title size="headline">{t('Audio')}</Title>
          <Toggle label={t('Sound effects')} value={env.prefs.soundEffects} onValueChange={(soundEffects) => env.setAudio({ soundEffects })} />
          <Toggle label={t('Background music')} value={env.prefs.music} onValueChange={(music) => env.setAudio({ music })} />
        </View>
      </PixelFrame>
      <PixelFrame>
        <View style={{ gap: 12 }}>
          <Title size="headline">{t('Language')}</Title>
          <Segmented
            value={language}
            onChange={(value) => {
              const next = value === 'system' ? null : value;
              env.setLanguage(next);
              setLanguage(next);
            }}
            options={[
              { value: 'system', label: t('System') },
              { value: 'en', label: 'English' },
              { value: 'zh-Hant', label: '繁體中文' },
            ]}
          />
        </View>
      </PixelFrame>
      <PixelFrame>
        <View style={{ gap: 12 }}>
          <Title size="headline">{t('Server')}</Title>
          <ServerForm showTest={false} />
          <PixelDestination title={t('Connection')} icon="wifi" href="/profile/connection" />
        </View>
      </PixelFrame>
    </Screen>
  );
}
