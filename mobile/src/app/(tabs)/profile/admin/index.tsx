import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'expo-router';
import { useState } from 'react';
import { Alert, Pressable, RefreshControl, ScrollView, Text, View } from 'react-native';

import { describeError } from '../../../../api/problem';
import { isAdmin, type ImageMatch } from '../../../../api/types';
import { Body, Caption, PixelField, PixelDestination, PixelFrame, ServerNotice, TextButton, Unavailable, useT } from '../../../../components/retro';
import { trackTitle } from '../../../../features/play/tracks';
import { ArtifactThumb } from '../../../../features/admin/shared';
import { useApp } from '../../../../state/app';
import { useObserved } from '../../../../state/observable';
import { usePalette } from '../../../../theme/colors';
import { RetroType } from '../../../../theme/type';

/** Draft and published artifacts. Admins only. Ports AdminArtifactsView. */
export default function AdminArtifacts() {
  const app = useApp();
  const env = useObserved(app.env);
  const p = usePalette();
  const t = useT();
  const queryClient = useQueryClient();
  const [description, setDescription] = useState('');
  const [matches, setMatches] = useState<ImageMatch[] | null>(null);
  const [searching, setSearching] = useState(false);
  const search = async () => {
    setSearching(true);
    setMatches(null);
    setMessage(null);
    try {
      setMatches(await env.client.searchCorpusImages('history', description.trim()));
    } catch (error) {
      setMessage(t(describeError(error)));
    } finally {
      setSearching(false);
    }
  };
  const [message, setMessage] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ['admin', 'artifacts', env.client.kind],
    queryFn: () => env.client.adminArtifacts(),
    enabled: isAdmin(env.user) && env.accessBlock === null,
  });

  if (!isAdmin(env.user)) return <Unavailable icon="lock" title={t('Admins only')} description={t('This account cannot edit artifacts.')} />;

  const remove = (id: string, name: string) =>
    Alert.alert(t('Delete this artifact?'), name || t('Future learning sessions will skip this artifact.'), [
      { text: t('Cancel'), style: 'cancel' },
      {
        text: t('Delete'),
        style: 'destructive',
        onPress: async () => {
          try {
            await env.client.deleteArtifact(id);
            await queryClient.invalidateQueries({ queryKey: ['admin', 'artifacts'] });
          } catch (error) {
            setMessage(t(describeError(error)));
          }
        },
      },
    ]);

  const artifacts = query.data ?? [];
  const error = env.accessBlock ?? message ?? (query.error ? t(describeError(query.error)) : null);

  return (
    <ScrollView
      style={{ backgroundColor: p.paper }}
      contentContainerStyle={{ padding: 16, gap: 14, maxWidth: 720, width: '100%', alignSelf: 'center' }}
      refreshControl={<RefreshControl refreshing={query.isRefetching} onRefresh={() => void query.refetch()} />}>
      <PixelDestination title={t('New artifact')} icon="newItem" href="/profile/admin/new" />
      <PixelField title={t('Describe a History reveal image')} value={description} onChangeText={setDescription} />
      <TextButton title={t('Find matching images')} disabled={searching || !description.trim()} onPress={() => void search()} />
      {matches?.length === 0 ? <Caption>{t('No indexed images found')}</Caption> : null}
      {matches?.map(match => <Link key={match.artifact_id} href={{ pathname: '/profile/admin/[id]', params: { id: match.artifact_id } }} asChild>
        <Pressable accessibilityRole="link" style={{ flexDirection: 'row', gap: 12, alignItems: 'center' }}>
          <ArtifactThumb id={match.artifact_id} path={match.image_url} size={56} hasImage />
          <Body>{match.name}</Body>
        </Pressable>
      </Link>)}
      {error ? <ServerNotice message={error} /> : null}
      {!query.isLoading && artifacts.length === 0 ? <Body secondary size="subheadline">{t('No artifacts yet')}</Body> : null}
      {artifacts.map((artifact) => (
        <PixelFrame key={artifact.id} padding={12}>
          <View style={{ gap: 8 }}>
            <Link href={{ pathname: '/profile/admin/[id]', params: { id: artifact.id } }} asChild>
              <Pressable accessibilityRole="link" style={{ flexDirection: 'row', gap: 12, alignItems: 'center' }}>
                <ArtifactThumb id={artifact.id} hasImage={artifact.has_image} size={64} />
                <View style={{ flex: 1, gap: 4 }}>
                  <Text style={[RetroType.headline, { color: p.ink }]}>{artifact.name_en}</Text>
                  <Caption>
                    {artifact.status} · {t(trackTitle(artifact.theme))}
                  </Caption>
                </View>
              </Pressable>
            </Link>
            <TextButton title={t('Delete')} onPress={() => remove(artifact.id, artifact.name_en)} />
          </View>
        </PixelFrame>
      ))}
    </ScrollView>
  );
}
