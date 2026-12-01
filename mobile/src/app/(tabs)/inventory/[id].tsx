import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Alert, Pressable, Text, View } from 'react-native';

import { formatScore, ItemArtwork, ScoreBars, ScorePartLines, TierBadge } from '../../../components/game';
import { Body, Loading, PixelFrame, Screen, TextButton, Title, Unavailable, useT } from '../../../components/retro';
import { useApp } from '../../../state/app';
import { useObserved } from '../../../state/observable';
import { usePalette } from '../../../theme/colors';
import { RetroType } from '../../../theme/type';

/** One item: score, materials, markings, lineage, and history. Ports ItemDetailView. */
export default function ItemDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const app = useApp();
  const inventory = useObserved(app.inventory);
  const play = useObserved(app.play);
  const p = usePalette();
  const t = useT();
  const [discarding, setDiscarding] = useState(false);

  useEffect(() => {
    if (id) void app.inventory.loadDetail(id);
  }, [app, id]);

  const detail = inventory.detail?.id === id ? inventory.detail : null;

  const confirmDiscard = () =>
    Alert.alert(t('Throw this away for good?'), t('It leaves your inventory permanently. Open trades that use it are cancelled.'), [
      { text: t('Keep it'), style: 'cancel' },
      {
        text: t('Throw away'),
        style: 'destructive',
        onPress: async () => {
          setDiscarding(true);
          const message = await inventory.discard(id);
          setDiscarding(false);
          if (message) {
            Alert.alert(t("Couldn't throw it away"), message);
            return;
          }
          if (app.chat.attachedItemId === id) app.chat.set({ attachedItemId: null });
          router.back();
        },
      },
    ]);

  const options = {
    title: detail?.title ?? t('Item'),
    headerRight: detail && !detail.discovery ? () => <TextButton title={t('Throw away')} destructive disabled={discarding} onPress={confirmDiscard} testID="inventory.discard" /> : undefined,
  };

  if (inventory.detailState.kind === 'loading' || (!detail && inventory.detailState.kind === 'loaded')) {
    return (
      <>
        <Stack.Screen options={options} />
        <Loading title={t('Loading item')} />
      </>
    );
  }
  if (inventory.detailState.kind === 'failed') {
    return (
      <>
        <Stack.Screen options={options} />
        <Unavailable
          title={t("This item didn't load")}
          description={inventory.detailState.message}
          action={<TextButton title={t('Try again')} onPress={() => void inventory.loadDetail(id)} />}
        />
      </>
    );
  }
  if (!detail) {
    return (
      <>
        <Stack.Screen options={options} />
        <Unavailable icon="question" title={t('Item missing')} description={t('This item is no longer in the inventory.')} />
      </>
    );
  }

  const section = (title: string, children: React.ReactNode) => (
    <PixelFrame>
      <View style={{ gap: 8 }}>
        <Title size="headline">{t(title)}</Title>
        {children}
      </View>
    </PixelFrame>
  );

  return (
    <Screen>
      <Stack.Screen options={options} />
      <ItemArtwork path={detail.image_url} height={220} interactive />
      <Body>{detail.description}</Body>
      {detail.discovery && <>
        <Body>{detail.discovery.clue}</Body>
        {play.session?.id === detail.discovery.session_id && play.session.status === 'active' && (play.session.learning?.phase === 'final_submission' ?
          <TextButton disabled={play.sendsArePaused} title={t('Submit this item')} onPress={() => play.submitFinal(detail.id)} /> :
          <TextButton title={t('Discuss in Chat')} onPress={() => { app.chat.set({ attachedItemId: detail.id }); router.push({ pathname: '/chat', params: { discuss: detail.id } }); }} />)}
      </>}
      {detail.score ? (
        <>
          <TierBadge tier={detail.score.tier} />
          <ScoreBars score={detail.score} />
        </>
      ) : null}
      <ScorePartLines parts={detail.score_parts} />
      {detail.materials.length > 0 ? section('Materials', <Body>{detail.materials.join(', ')}</Body>) : null}
      {detail.markings.length > 0 ? section('Markings', detail.markings.map((m) => <Body key={m}>{m}</Body>)) : null}
      {detail.parent_items.length > 0
        ? section(
            'Lineage',
            detail.parent_items.map((parent) => (
              <TextButton key={parent.id} title={parent.title} onPress={() => router.push({ pathname: '/inventory/[id]', params: { id: parent.id } })} />
            )),
          )
        : null}
      {detail.scores.length > 0
        ? section(
            'Earlier scores',
            detail.scores.map((score) => (
              <Pressable key={`${score.session_id}-${score.scored_at}`} style={{ flexDirection: 'row', alignItems: 'center' }} accessible>
                <View style={{ flex: 1 }}>
                  <TierBadge tier={score.tier} />
                </View>
                <Text style={[RetroType.label, { color: p.ink, fontVariant: ['tabular-nums'] }]}>{formatScore(score.aggregate)}</Text>
              </Pressable>
            )),
          )
        : null}
    </Screen>
  );
}
