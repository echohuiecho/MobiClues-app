import { useState } from 'react';
import { View } from 'react-native';

import { isAdmin } from '../../../api/types';
import { describeError } from '../../../api/problem';
import { Caption, PixelDestination, PixelField, PixelFrame, RetroButton, Screen, Title, useT } from '../../../components/retro';
import { FriendCodeLine } from '../../../features/settings/FriendCode';
import { useApp } from '../../../state/app';
import { useObserved } from '../../../state/observable';
import { usePalette } from '../../../theme/colors';

/** Who is signed in, the friend code, and links to trades, journal, settings, and admin tools. */
export default function Profile() {
  const app = useApp();
  const env = useObserved(app.env);
  const trades = useObserved(app.trades);
  const p = usePalette();
  const t = useT();
  const user = env.user;
  const admin = isAdmin(user);
  const incoming = trades.incomingCount;

  return (
    <Screen>
      {user ? (
        <>
          <PixelFrame>
            <View style={{ gap: 10 }}>
              <Title>{user.display_name}</Title>
              <Caption>{admin ? t('Admin') : t('Learner')}</Caption>
              <FriendCodeLine code={user.friend_code} />
              <Caption>{t('Trades use this code. Another learner enters it when they offer an item.')}</Caption>
            </View>
          </PixelFrame>
          {admin ? <NewLearnerForm /> : null}
          <RetroButton title={t('Sign out')} fill={p.ink} labelColor={p.paper} onPress={() => void app.signOut()} testID="profile.signOut" />
        </>
      ) : null}
      <PixelDestination
        title={incoming > 0 ? `${t('Trades')} (${incoming})` : t('Trades')}
        icon="trade"
        detail={t('Offer an item to another friend code')}
        href="/profile/trades"
      />
      <PixelDestination title={t('Clue history')} icon="book" href="/journal" />
      <PixelDestination title={t('Settings')} icon="gear" detail={t('Server, sound, and connection')} href="/profile/settings" />
      {admin ? (
        <>
          <PixelDestination title={t('Diagnostics')} icon="stethoscope" href="/profile/diagnostics" />
          <PixelDestination title={t('Artifacts')} icon="stack" href="/profile/admin" />
        </>
      ) : null}
    </Screen>
  );
}

function NewLearnerForm() {
  const app = useApp();
  const t = useT();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [note, setNote] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  return (
    <PixelFrame>
      <View style={{ gap: 12 }}>
        <Title size="headline">{t('New learner account')}</Title>
        <Caption>{t('Only an admin can add a learner. They sign in with this email and password on any phone.')}</Caption>
        <PixelField title={t('Name')} value={name} onChangeText={setName} testID="admin.player.name" autoCapitalize="words" />
        <PixelField
          title={t('Email')}
          value={email}
          onChangeText={setEmail}
          testID="admin.player.email"
          keyboardType="email-address"
          autoComplete="off"
        />
        <PixelField title={t('Password (at least 6 characters)')} value={password} onChangeText={setPassword} secure testID="admin.player.password" />
        <RetroButton
          title={working ? t('Creating…') : t('Create learner account')}
          testID="admin.player.create"
          disabled={working || !name.trim() || !email.trim() || password.length < 6}
          onPress={async () => {
            setWorking(true);
            try {
              await app.env.createPlayer(name, email, password);
              setNote(t('Created {{0}}.', { 0: name.trim() }));
              setName('');
              setEmail('');
              setPassword('');
            } catch (error) {
              setNote(t(describeError(error)));
            } finally {
              setWorking(false);
            }
          }}
        />
        {note ? <Caption>{note}</Caption> : null}
      </View>
    </PixelFrame>
  );
}
