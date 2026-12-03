import { useQueryClient } from '@tanstack/react-query';
import * as ImagePicker from 'expo-image-picker';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { describeError } from '../../../../api/problem';
import type { AdminArtifact, ArtifactPatch } from '../../../../api/types';
import { Body, ChoiceList, PixelField, RetroButton, Screen, ServerNotice, TextButton, useT } from '../../../../components/retro';
import { ArtifactThumb, PixelGroup } from '../../../../features/admin/shared';
import { ARTIFACT_TRACKS, trackTitle } from '../../../../features/play/tracks';
import { preparePhoto } from '../../../../privacy/sanitize';
import { useApp } from '../../../../state/app';
import { usePalette } from '../../../../theme/colors';

const teachingFields = {
  topic: 'Learning topic',
  objectives: 'Learning objectives',
  concepts: 'Prior knowledge concepts',
  context: 'Approved opening context',
  recall: 'Recall question',
  conceptual: 'Conceptual question',
  applied: 'Applied question',
} as const;

export default function ArtifactDraft() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const app = useApp();
  const client = app.env.client;
  const p = usePalette();
  const t = useT();
  const queryClient = useQueryClient();
  const [artifact, setArtifact] = useState<AdminArtifact | null>(null);
  const [nameEn, setNameEn] = useState('');
  const [nameZh, setNameZh] = useState('');
  const [aliases, setAliases] = useState('');
  const [track, setTrack] = useState(ARTIFACT_TRACKS[0]);
  const [sourceTitle, setSourceTitle] = useState('');
  const [sourceURL, setSourceURL] = useState('');
  const [reading, setReading] = useState('');
  const [summary, setSummary] = useState('');
  const [riddle, setRiddle] = useState('');
  const [guide, setGuide] = useState<AdminArtifact['pedagogy']>(null);
  const [restrictions, setRestrictions] = useState('');
  const [imageLink, setImageLink] = useState('');
  const [working, setWorking] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [stamp, setStamp] = useState(0);

  const apply = useCallback((loaded: AdminArtifact) => {
    setArtifact(loaded);
    setNameEn(loaded.name_en);
    setNameZh(loaded.name_zh_hant);
    setAliases(loaded.aliases.join(', '));
    setTrack(ARTIFACT_TRACKS.includes(loaded.theme) ? loaded.theme : ARTIFACT_TRACKS[0]);
    setSummary(loaded.summary);
    setReading(loaded.reading_text ?? '');
    setSourceTitle(loaded.sources[0]?.title ?? '');
    setSourceURL(loaded.sources[0]?.url ?? '');
    setRiddle(loaded.clue_ladder[0] ?? '');
    setGuide(loaded.pedagogy);
    setRestrictions(loaded.pedagogy?.restricted_facts.join('\n') ?? '');
  }, []);

  useEffect(() => {
    client
      .adminArtifact(id)
      .then((loaded) => {
        apply(loaded);
        setMessage(null);
      })
      .catch((error: unknown) => setMessage(t(describeError(error))));
  }, [client, id, apply, t]);

  const patch = (): ArtifactPatch => {
    const names = aliases
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    return {
      name_en: nameEn,
      name_zh_hant: nameZh,
      aliases: names,
      pedagogy: guide ? {
        ...guide,
        restricted_facts: restrictions.split('\n').map(line => line.trim()).filter(Boolean),
      } : undefined,
      theme: track,
      clue_ladder: [riddle.trim(), ...(artifact?.clue_ladder.slice(1) ?? [])],
      summary,
      reading_text: reading,
      sources: [...(sourceTitle.trim() || sourceURL.trim() ? [{ title: sourceTitle.trim(), url: sourceURL.trim() }] : []), ...(artifact?.sources.slice(1) ?? [])],
    };
  };

  const run = async (work: () => Promise<string | null>) => {
    setWorking(true);
    try {
      const note = await work();
      if (note) setMessage(t(note));
      await queryClient.invalidateQueries({ queryKey: ['admin', 'artifacts'] });
    } catch (error) {
      setMessage(t(describeError(error)));
    } finally {
      setWorking(false);
    }
  };

  const upload = () =>
    run(async () => {
      const picked = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 1, exif: false });
      if (picked.canceled || !picked.assets[0]) return null;
      const prepared = await preparePhoto(picked.assets[0].uri);
      setArtifact(await client.uploadArtifactImage(id, prepared.uri));
      setStamp((s) => s + 1);
      return 'Image saved.';
    });

  return (
    <Screen>
      <Stack.Screen options={{ title: nameEn || t('Artifact') }} />
      {!artifact && !message ? <ActivityIndicator color={p.accent} /> : null}
      <PixelGroup title={t('Name')}>
        <PixelField title={t('English')} value={nameEn} onChangeText={setNameEn} autoCapitalize="words" />
        <PixelField title="中文" value={nameZh} onChangeText={setNameZh} />
        <PixelField title={t('Aliases, separated by commas')} value={aliases} onChangeText={setAliases} />
        <ChoiceList options={ARTIFACT_TRACKS.map((name) => ({ key: name, value: name, label: t(trackTitle(name)) }))} selected={track} onSelect={setTrack} />
      </PixelGroup>
      <PixelGroup title={t('Corpus reading')}>
        <PixelField title={t('Title')} value={sourceTitle} onChangeText={setSourceTitle} />
        <PixelField title="https://" value={sourceURL} onChangeText={setSourceURL} keyboardType="url" />
        <PixelField title={t('Passages from the first cited source')} value={reading} multiline onChangeText={setReading} />
      </PixelGroup>
      <PixelField title={t('Opening riddle')} value={riddle} multiline autoCapitalize="sentences" onChangeText={setRiddle} />
      {guide && <PixelGroup title={t('Knowledge Checker')}>
        <Body secondary>{t('Use the corpus to describe the surrounding topic without naming the artifact. The tutor adapts each question to the learner and can use your wording as a fallback.')}</Body>
        <Body secondary>{t('Write one open question per stage, up to 25 words each.')}</Body>
        {(Object.keys(teachingFields) as (keyof typeof teachingFields)[]).map(key => (
          <PixelField key={key} title={t(teachingFields[key])} value={guide[key]} multiline
            onChangeText={value => setGuide(previous => previous && ({ ...previous, [key]: value }))} />
        ))}
        <Body secondary>{t('Enter one private phrase per line. Join facts with + to block a combination. Names and aliases are protected automatically.')}</Body>
        <PixelField title={t('Restricted facts')} value={restrictions} multiline onChangeText={setRestrictions} />
      </PixelGroup>}
      <PixelGroup title={t('Summary')}>
        <PixelField title={t('Reveal summary')} value={summary} onChangeText={setSummary} multiline autoCapitalize="sentences" />
      </PixelGroup>
      <PixelGroup title={t('Image')}>
        <ArtifactThumb id={id} hasImage={artifact?.has_image === true} size="wide" stamp={stamp} />
        <PixelField title={t('https:// image link')} value={imageLink} onChangeText={setImageLink} keyboardType="url" />
        <RetroButton
          title={t('Use link')}
          disabled={working || !imageLink}
          onPress={() =>
            void run(async () => {
              setArtifact(await client.linkArtifactImage(id, imageLink));
              setStamp((s) => s + 1);
              return 'Image saved.';
            })
          }
        />
        <TextButton title={t('Upload')} disabled={working} onPress={() => void upload()} />
      </PixelGroup>
      {message ? <ServerNotice message={message} /> : null}
      <RetroButton
        title={working ? t('Working…') : t('Save')}
        disabled={working || !artifact}
        onPress={() =>
          void run(async () => {
            apply(await client.updateArtifact(id, patch()));
            return 'Saved.';
          })
        }
      />
      <RetroButton
        title={t('Publish')}
        fill={p.teal}
        disabled={working || !artifact}
        onPress={() =>
          void run(async () => {
            apply(await client.updateArtifact(id, patch()));
            apply(await client.publishArtifact(id));
            return 'Published. This hidden artifact is available for new sessions.';
          })
        }
      />
      <RetroButton
        title={t('Delete artifact')}
        fill={p.ink}
        labelColor={p.paper}
        disabled={working || !artifact}
        onPress={() =>
          void run(async () => {
            await client.deleteArtifact(id);
            router.back();
            return null;
          })
        }
      />
    </Screen>
  );
}
