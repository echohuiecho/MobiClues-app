import { useQueryClient } from '@tanstack/react-query';
import * as ImagePicker from 'expo-image-picker';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { describeError } from '../../../../api/problem';
import type { AdminArtifact, ArtifactPatch, Difficulty } from '../../../../api/types';
import { ChoiceList, PixelField, RetroButton, Screen, Segmented, ServerNotice, TextButton, useT } from '../../../../components/retro';
import { ArtifactThumb, PixelGroup } from '../../../../features/admin/shared';
import { ARTIFACT_THEMES, DIFFICULTY_TITLE } from '../../../../features/play/themes';
import { preparePhoto } from '../../../../privacy/sanitize';
import { useApp } from '../../../../state/app';
import { usePalette } from '../../../../theme/colors';

/** Edit names, clues, summary, and picture, then publish. Ports ArtifactDraftView. */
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
  const [theme, setTheme] = useState(ARTIFACT_THEMES[0]);
  const [difficulty, setDifficulty] = useState<Difficulty>('hard');
  const [summary, setSummary] = useState('');
  const [clues, setClues] = useState<string[]>(['', '', '', '', '']);
  const [imageLink, setImageLink] = useState('');
  const [imagePrompt, setImagePrompt] = useState('');
  const [working, setWorking] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [stamp, setStamp] = useState(0);

  const apply = useCallback((loaded: AdminArtifact) => {
    setArtifact(loaded);
    setNameEn(loaded.name_en);
    setNameZh(loaded.name_zh_hant);
    setAliases(loaded.aliases.join(', '));
    setTheme(ARTIFACT_THEMES.includes(loaded.theme) ? loaded.theme : ARTIFACT_THEMES[0]);
    setDifficulty(loaded.difficulty ?? 'hard');
    setSummary(loaded.summary);
    setClues(Array.from({ length: 5 }, (_, i) => loaded.clue_ladder[i] ?? ''));
    setImagePrompt(loaded.image_prompt ?? '');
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
      aliases: names.length ? names : null,
      theme,
      clue_ladder: clues,
      summary,
      image_prompt: imagePrompt || null,
      difficulty,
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
      apply(await client.uploadArtifactImage(id, prepared.uri));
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
      <PixelGroup title={t('Clues')}>
        {clues.map((clue, index) => (
          <PixelField
            key={index}
            title={t('Clue {{0}}', { 0: index + 1 })}
            value={clue}
            multiline
            autoCapitalize="sentences"
            onChangeText={(text) => setClues((all) => all.map((c, i) => (i === index ? text : c)))}
          />
        ))}
      </PixelGroup>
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
              apply(await client.linkArtifactImage(id, imageLink));
              setStamp((s) => s + 1);
              return 'Image saved.';
            })
          }
        />
        <TextButton title={t('Upload')} disabled={working} onPress={() => void upload()} />
        <PixelField title={t('FLUX prompt')} value={imagePrompt} onChangeText={setImagePrompt} multiline />
        <RetroButton
          title={t('Generate with FLUX')}
          disabled={working}
          onPress={() =>
            void run(async () => {
              apply(await client.generateArtifactImage(id, imagePrompt || null));
              setStamp((s) => s + 1);
              return 'Image saved.';
            })
          }
        />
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
            return 'Published. New expeditions can draw this artifact.';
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
