import { useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';

import { describeError } from '../../../../api/problem';
import type { SourceInput } from '../../../../api/types';
import { ChoiceList, PixelField, RetroButton, Screen, ServerNotice, useT } from '../../../../components/retro';
import { PixelGroup } from '../../../../features/admin/shared';
import { ARTIFACT_TRACKS, trackTitle } from '../../../../features/play/tracks';
import { useApp } from '../../../../state/app';

/** Ask the server to draft an artifact from criteria. Ports NewArtifactView. */
export default function NewArtifact() {
  const app = useApp();
  const t = useT();
  const queryClient = useQueryClient();
  const [criteria, setCriteria] = useState('');
  const [track, setTrack] = useState(ARTIFACT_TRACKS[0]);
  const [sourceTitle, setSourceTitle] = useState('');
  const [sourceURL, setSourceURL] = useState('');
  const [working, setWorking] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const draft = async () => {
    setWorking(true);
    const title = sourceTitle.trim();
    const url = sourceURL.trim();
    const sources: SourceInput[] = title && url ? [{ title, url }] : [];
    try {
      const created = await app.env.client.createArtifact({ criteria, theme: track, sources });
      await queryClient.invalidateQueries({ queryKey: ['admin', 'artifacts'] });
      router.replace({ pathname: '/profile/admin/[id]', params: { id: created.id } });
    } catch (error) {
      setMessage(t(describeError(error)));
    } finally {
      setWorking(false);
    }
  };

  return (
    <Screen>
      <PixelGroup title={t('Criteria')}>
        <PixelField
          title={t('What the artifact is, and what makes it recognisable')}
          value={criteria}
          onChangeText={setCriteria}
          multiline
          autoCapitalize="sentences"
        />
      </PixelGroup>
      <PixelGroup title={t('Learning track')}>
        <ChoiceList options={ARTIFACT_TRACKS.map((name) => ({ key: name, value: name, label: t(trackTitle(name)) }))} selected={track} onSelect={setTrack} />
      </PixelGroup>
      <PixelGroup title={t('Source, optional')}>
        <PixelField title={t('Title')} value={sourceTitle} onChangeText={setSourceTitle} autoCapitalize="sentences" />
        <PixelField title="https://" value={sourceURL} onChangeText={setSourceURL} keyboardType="url" />
      </PixelGroup>
      {message ? <ServerNotice message={message} /> : null}
      <RetroButton title={working ? t('Drafting…') : t('Draft artifact')} disabled={working || !criteria.trim()} onPress={() => void draft()} />
    </Screen>
  );
}
