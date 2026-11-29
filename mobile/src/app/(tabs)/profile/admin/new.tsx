import { useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';

import { describeError } from '../../../../api/problem';
import type { Difficulty, SourceInput } from '../../../../api/types';
import { ChoiceList, PixelField, RetroButton, Screen, Segmented, ServerNotice, useT } from '../../../../components/retro';
import { PixelGroup } from '../../../../features/admin/shared';
import { ARTIFACT_THEMES, DIFFICULTY_TITLE } from '../../../../features/play/themes';
import { useApp } from '../../../../state/app';

/** Ask the server to draft an artifact from criteria. Ports NewArtifactView. */
export default function NewArtifact() {
  const app = useApp();
  const t = useT();
  const queryClient = useQueryClient();
  const [criteria, setCriteria] = useState('');
  const [theme, setTheme] = useState(ARTIFACT_THEMES[0]);
  const [difficulty, setDifficulty] = useState<Difficulty>('hard');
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
      const created = await app.env.client.createArtifact({ criteria, theme, sources, difficulty });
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
      <PixelGroup title={t('Theme')}>
        <ChoiceList options={ARTIFACT_THEMES.map((name) => ({ key: name, value: name, label: name }))} selected={theme} onSelect={setTheme} />
        <Segmented
          value={difficulty}
          onChange={setDifficulty}
          options={[
            { value: 'easy', label: t(DIFFICULTY_TITLE.easy) },
            { value: 'hard', label: t(DIFFICULTY_TITLE.hard) },
          ]}
        />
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
