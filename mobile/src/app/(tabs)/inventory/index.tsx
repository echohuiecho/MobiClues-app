import { router, Stack, useFocusEffect } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import { Alert, FlatList, Pressable, RefreshControl, Text, useWindowDimensions, View } from 'react-native';

import type { Item, Tier } from '../../../api/types';
import { TIERS } from '../../../api/types';
import { ItemCard, spokenCard } from '../../../components/game';
import { Icon } from '../../../components/Icon';
import { Loading, PixelFrame, RetroButton, TextButton, Unavailable, useT } from '../../../components/retro';
import { TarotCardOverlay } from '../../../features/inventory/TarotCard';
import { useApp } from '../../../state/app';
import { useObserved } from '../../../state/observable';
import { usePalette } from '../../../theme/colors';
import { RetroType } from '../../../theme/type';

/** Card grid with tier filter, sort, and the fusion tray. Ports InventoryView.swift. */
export default function InventoryScreen() {
  const app = useApp();
  const inventory = useObserved(app.inventory);
  const play = useObserved(app.play);
  const p = usePalette();
  const t = useT();
  const { width } = useWindowDimensions();
  const [tierFilter, setTierFilter] = useState<Tier | null>(null);
  const [newestFirst, setNewestFirst] = useState(true);
  const [tarot, setTarot] = useState<Item | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  useFocusEffect(
    useCallback(() => {
      void (async () => {
        await app.play.restoreActiveSession();
        await app.inventory.reload();
      })();
    }, [app]),
  );

  const visible = useMemo(() => {
    let list = inventory.items;
    if (tierFilter) list = list.filter((i) => i.score?.tier === tierFilter);
    return newestFirst ? list : [...list].reverse();
  }, [inventory.items, tierFilter, newestFirst]);

  const columns = Math.max(1, Math.floor((Math.min(width, 1100) - 32) / (width >= 700 ? 190 : 170)));

  const openFilter = () =>
    Alert.alert(t('Filter and sort'), undefined, [
      { text: newestFirst ? t('Sort: oldest first') : t('Sort: newest first'), onPress: () => setNewestFirst(!newestFirst) },
      { text: t('All tiers'), onPress: () => setTierFilter(null) },
      ...TIERS.map((tier) => ({ text: tier, onPress: () => setTierFilter(tier) })),
      { text: t('Cancel'), style: 'cancel' as const },
    ]);

  const header = () => (
    <View style={{ flexDirection: 'row', gap: 16, alignItems: 'center' }}>
      <Pressable accessibilityRole="button" accessibilityLabel={t('Filter and sort')} onPress={openFilter} hitSlop={10}>
        <Icon name="filter" color={p.accent} size={24} />
      </Pressable>
      {play.session && (!play.session.learning || play.session.learning.phase === 'discovery') && <TextButton
        disabled={!inventory.fuseMode && (play.session.learning?.fusions ?? 0) > 0}
        testID="inventory.fuse"
        title={inventory.fuseMode ? t('Done') : t('Fuse')}
        onPress={() => inventory.setFuseMode(!inventory.fuseMode)}
      />}
    </View>
  );

  let body;
  if (inventory.state.kind === 'loading') {
    body = <Loading title={t('Loading inventory')} />;
  } else if (inventory.state.kind === 'failed') {
    body = (
      <Unavailable
        title={t("Inventory didn't load")}
        description={inventory.state.message}
        action={<TextButton title={t('Try again')} onPress={() => void inventory.reload()} />}
      />
    );
  } else if (inventory.state.kind === 'empty') {
    body = (
      <Unavailable
        title={t('Nothing here yet')}
        description={t('Photograph an object to begin.')}
        art={require('../../../../assets/images/ArtEmptyInventory.png')}
      />
    );
  } else {
    body = (
      <FlatList
        key={columns}
        data={visible}
        numColumns={columns}
        keyExtractor={(item) => item.id}
        contentContainerStyle={{ padding: 16, gap: 12, paddingBottom: inventory.fuseMode ? 200 : 24 }}
        columnWrapperStyle={columns > 1 ? { gap: 12 } : undefined}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={async () => {
              setRefreshing(true);
              await inventory.reload();
              setRefreshing(false);
            }}
          />
        }
        ListEmptyComponent={<Unavailable icon="filter" title={t('No items in this tier')} description={t('Try another tier.')} />}
        renderItem={({ item }) => {
          const selected = inventory.selected.includes(item.id);
          return (
            <Pressable
              testID={`item.${item.id}`}
              style={{ flex: 1 / columns }}
              accessibilityRole="button"
              accessibilityState={{ selected: inventory.fuseMode && selected }}
              accessibilityLabel={spokenCard(item, t)}
              onPress={() => ((inventory.fuseMode && play.session && (!play.session.learning || play.session.learning.phase === 'discovery')) ? inventory.toggle(item.id) : setTarot(item))}>
              <ItemCard item={item} selected={selected} />
            </Pressable>
          );
        }}
      />
    );
  }

  return (
    <View style={{ flex: 1, backgroundColor: p.paper }}>
      <Stack.Screen options={{ headerRight: header }} />
      {body}
      {inventory.fuseMode && play.session && (!play.session.learning || play.session.learning.phase === 'discovery') ? (
        <View style={{ position: 'absolute', left: 8, right: 8, bottom: 8 }}>
          <FusionTray
            items={inventory.selected.map((id) => inventory.item(id)).filter((i): i is Item => i !== undefined)}
            canConfirm={inventory.canFuse && !play.sendsArePaused && (!play.session?.learning || (play.session.learning.phase === 'discovery' && play.session.learning.fusions < 1))}
            hasExpedition={play.session?.status === 'active'}
            confirm={() => {
              if (inventory.selected.length !== 2) return;
              const [a, b] = inventory.selected;
              play.fuse(a, b);
              inventory.clearSelection();
            }}
          />
        </View>
      ) : null}
      {tarot ? (
        <TarotCardOverlay
          item={tarot}
          close={() => setTarot(null)}
          expand={() => {
            const id = tarot.id;
            setTarot(null);
            router.push({ pathname: '/inventory/[id]', params: { id } });
          }}
        />
      ) : null}
    </View>
  );
}

function FusionTray({ items, canConfirm, hasExpedition, confirm }: { items: Item[]; canConfirm: boolean; hasExpedition: boolean; confirm: () => void }) {
  const p = usePalette();
  const t = useT();
  const prompt = !hasExpedition
    ? t('Fusing these starts an expedition.')
    : items.length === 2
      ? t('Two items selected')
      : t('Choose two different items');
  const slot = (item: Item | undefined, index: number) => (
    <View
      key={index}
      accessible
      accessibilityLabel={item ? t('Selected, {{0}}', { 0: item.title }) : t('Empty slot')}
      style={{ flex: 1, minHeight: 44, padding: 8, borderWidth: 2, borderColor: p.ink, justifyContent: 'center' }}>
      <Text numberOfLines={2} style={[RetroType.subheadline, { color: item ? p.ink : p.secondary }]}>
        {item ? item.title : t('Empty slot')}
      </Text>
    </View>
  );
  return (
    <PixelFrame>
      <View style={{ gap: 8 }}>
        <Text style={[RetroType.subheadline, { color: p.ink }]}>{prompt}</Text>
        <View style={{ flexDirection: 'row', gap: 8, alignItems: 'center' }}>
          {slot(items[0], 0)}
          {slot(items[1], 1)}
          <RetroButton compact title={t('Fuse these')} disabled={!canConfirm} onPress={confirm} testID="fusion.confirm" />
        </View>
        <Text style={[RetroType.footnote, { color: p.secondary }]}>{t('Parents stay in your inventory.')}</Text>
      </View>
    </PixelFrame>
  );
}
