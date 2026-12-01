import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { View } from 'react-native';

import { describeError } from '../../api/problem';
import type { SessionSummary } from '../../api/types';
import { Body, Caption, PixelField, PixelFrame, RetroButton, Screen, ServerNotice, TextButton, Title, useT } from '../../components/retro';
import { useApp } from '../../state/app';
import { trackTitle } from './tracks';

export function SessionLibrary({ create, opened }: { create: () => void; opened: () => void }) {
  const app = useApp();
  const t = useT();
  const [edit, setEdit] = useState<{ id: string; action: 'rename' | 'delete' } | null>(null);
  const [title, setTitle] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const query = useQuery({
    queryKey: ['learning-sessions', app.env.client.kind, app.env.prefs.serverURL, app.env.user?.id],
    queryFn: () => app.env.client.listSessions(),
    refetchOnMount: 'always',
    enabled: !app.env.accessBlock,
  });

  async function perform(work: () => Promise<void>) {
    if (pending) return;
    setPending(true);
    setError('');
    try { await work(); }
    catch (failure) { setError(t(describeError(failure))); }
    finally { setPending(false); }
  }

  async function save(row: SessionSummary) {
    if (edit?.action === 'delete') {
      await app.env.client.deleteSession(row.id);
      if (app.play.session?.id === row.id) {
        app.play.leaveAccount();
        app.chat.clear();
        app.inventory.clear();
      }
      setEdit(null);
      try {
        await app.env.outbox.forgetSession(row.id);
      } finally {
        await query.refetch();
      }
      return;
    } else {
      const updated = await app.env.client.renameSession(row.id, title.trim());
      if (app.play.session?.id === row.id) await app.play.openSession(updated.id);
    }
    setEdit(null);
    await query.refetch();
  }

  return <Screen>
    <Title>{t('Learning sessions')}</Title>
    {app.env.accessBlock && <ServerNotice message={app.env.accessBlock} />}
    <RetroButton title={t('New learning session')} testID="sessions.new" disabled={pending || !!app.env.accessBlock} onPress={create} />
    {error ? <ServerNotice message={error} /> : null}
    {query.isLoading && <Caption>{t('Loading sessions…')}</Caption>}
    {query.isError && <><ServerNotice message={t(describeError(query.error))} /><TextButton title={t('Try again')} onPress={() => void query.refetch()} /></>}
    {query.isSuccess && !query.data.length && <Body secondary>{t('Your learning sessions will appear here.')}</Body>}
    {query.data?.map(row => {
      const name = row.title || t(trackTitle(row.theme ?? 'Learning session'));
      return <PixelFrame key={row.id}><View style={{ gap: 8 }}>
        <TextButton title={name} disabled={pending} onPress={() => void perform(async () => { await app.play.openSession(row.id); opened(); })} />
        <Caption>{new Date(row.started_at).toLocaleString()} · {t('Round {{0}} of {{1}}', { 0: row.round_no, 1: row.max_rounds })} · {t(row.status === 'active' ? 'In progress' : 'Completed')}</Caption>
        {edit?.id === row.id ? <>
          {edit.action === 'rename'
            ? <PixelField title={t('Session name')} value={title} onChangeText={setTitle} maxLength={80} />
            : <Body>{t('Remove this session, its conversation, and its items from your workspace?')}</Body>}
          <View style={{ flexDirection: 'row', gap: 16 }}>
            <TextButton title={t(edit.action === 'rename' ? 'Save' : 'Delete session')} disabled={pending || (edit.action === 'rename' && !title.trim())} onPress={() => void perform(() => save(row))} />
            <TextButton title={t('Cancel')} disabled={pending} onPress={() => setEdit(null)} />
          </View>
        </> : <View style={{ flexDirection: 'row', gap: 16 }}>
          <TextButton title={t('Rename')} disabled={pending} onPress={() => { setTitle(name); setEdit({ id: row.id, action: 'rename' }); }} />
          <TextButton title={t('Delete')} disabled={pending} onPress={() => setEdit({ id: row.id, action: 'delete' })} />
        </View>}
      </View></PixelFrame>;
    })}
  </Screen>;
}
