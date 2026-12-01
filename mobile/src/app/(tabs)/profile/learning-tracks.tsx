import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { View } from 'react-native';

import { describeError } from '../../../api/problem';
import { isAdmin, type TrackSettings } from '../../../api/types';
import { Body, Caption, ChoiceList, Loading, PixelFrame, RetroButton, Screen, ServerNotice, Title, Unavailable, useT } from '../../../components/retro';
import { trackTitle } from '../../../features/play/tracks';
import { useApp } from '../../../state/app';
import { useObserved } from '../../../state/observable';

function AssignmentEditor({ track, saved, save }: { track: TrackSettings; saved: boolean; save: (id: string | null) => Promise<void> }) {
  const t = useT();
  const [fixed, setFixed] = useState(track.fixed_artifact_id);
  const mutation = useMutation({ mutationFn: save });
  const choices = [
    { key: 'automatic', value: null, label: t('Automatic assignment') },
    ...track.targets.map(target => ({ key: 'target-' + target.artifact_id, value: target.artifact_id, label: target.name })),
  ];
  return <PixelFrame>
    <View style={{ gap: 12 }}>
      <Title size="headline">{t(trackTitle(track.track))}</Title>
      <Body>{t('Assign an unseen artifact when possible, or choose one published artifact for all learners starting this track.')}</Body>
      <ChoiceList options={choices} selected={fixed === null ? 'automatic' : 'target-' + fixed} onSelect={setFixed} />
      {mutation.error && <ServerNotice message={t(describeError(mutation.error))} />}
      <RetroButton title={t('Save assignment')} testID="tracks.save" busy={mutation.isPending}
        disabled={fixed === track.fixed_artifact_id || mutation.isPending}
        onPress={() => mutation.mutate(fixed)} />
      {saved && fixed === track.fixed_artifact_id && <Caption>{t('Assignment saved for new sessions.')}</Caption>}
    </View>
  </PixelFrame>;
}

export default function LearningTracks() {
  const env = useObserved(useApp().env);
  const t = useT();
  const cache = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [savedTrack, setSavedTrack] = useState<string | null>(null);
  const queryKey = ['educator-learning-tracks', env.client.kind, env.prefs.serverURL, env.user?.id];
  const query = useQuery({ queryKey, queryFn: () => env.client.trackSettings(), enabled: isAdmin(env.user) && !env.accessBlock });
  if (!isAdmin(env.user)) return <Unavailable icon="lock" title={t('Admins only')} description={t('This account cannot edit artifacts.')} />;
  if (env.accessBlock) return <Screen><ServerNotice message={env.accessBlock} /></Screen>;
  if (query.isPending) return <Loading title={t('Learning tracks')} />;
  if (query.isError) return <Screen><ServerNotice message={t(describeError(query.error))} /><RetroButton title={t('Retry')} onPress={() => void query.refetch()} /></Screen>;
  const tracks = query.data;
  const track = tracks.length === 1 ? tracks[0] : tracks.find(row => row.track === selected);
  const save = async (id: string | null) => {
    if (!track) return;
    await env.client.setTrackAssignment(track.track, id);
    cache.setQueryData<TrackSettings[]>(queryKey, rows => rows?.map(row => row.track === track.track ? { ...row, fixed_artifact_id: id } : row));
    setSavedTrack(track.track);
    await cache.invalidateQueries({ queryKey });
  };
  return <Screen>
    {tracks.length === 0 && <Caption>{t('No published learning tracks yet')}</Caption>}
    {tracks.length > 1 && <ChoiceList options={tracks.map(row => ({ key: row.track, value: row.track, label: t(trackTitle(row.track)) }))}
      selected={track?.track ?? null} onSelect={id => { setSelected(id); setSavedTrack(null); }} />}
    {track && <AssignmentEditor key={JSON.stringify([track.track, track.fixed_artifact_id])} track={track} saved={savedTrack === track.track} save={save} />}
  </Screen>;
}
