import { Stack, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { FlatList, RefreshControl, Text, View } from 'react-native';

import { describeError, isProblem } from '../../../api/problem';
import type { TradableItem, Trade } from '../../../api/types';
import { Body, Caption, ChoiceList, Loading, PixelField, PixelFrame, RetroButton, ServerNotice, TextButton, Title, Unavailable, useT } from '../../../components/retro';
import { Sheet } from '../../../components/Sheet';
import { useApp } from '../../../state/app';
import { useObserved } from '../../../state/observable';
import { canSendOffer, type ReturnChoice } from '../../../state/trades';
import { usePalette } from '../../../theme/colors';
import { RetroType } from '../../../theme/type';

/** Open and past trades, with offer, accept, decline, and cancel. Ports TradesView.swift. */
export default function Trades() {
  const app = useApp();
  const trades = useObserved(app.trades);
  const t = useT();
  const [offering, setOffering] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  useFocusEffect(
    useCallback(() => {
      void app.trades.reload();
    }, [app]),
  );

  let body;
  if (trades.state.kind === 'loading') body = <Loading title={t('Loading trades')} />;
  else if (trades.state.kind === 'failed')
    body = <Unavailable title={t("Trades didn't load")} description={trades.state.message} action={<TextButton title={t('Try again')} onPress={() => void trades.reload()} />} />;
  else if (trades.state.kind === 'empty') body = <Unavailable icon="trade" title={t('No trades')} description={t('Offer an item to a friend code.')} />;
  else
    body = (
      <FlatList
        data={trades.trades}
        keyExtractor={(trade) => trade.id}
        contentContainerStyle={{ padding: 16, gap: 12, maxWidth: 720, width: '100%', alignSelf: 'center' }}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={async () => {
              setRefreshing(true);
              await trades.reload();
              setRefreshing(false);
            }}
          />
        }
        ListHeaderComponent={trades.offerError ? <ServerNotice message={trades.offerError} /> : undefined}
        renderItem={({ item }) => <TradeRow trade={item} />}
      />
    );

  return (
    <View style={{ flex: 1 }}>
      <Stack.Screen options={{ headerRight: () => <TextButton title={t('Offer a trade')} onPress={() => setOffering(true)} /> }} />
      {body}
      <TradeOfferSheet visible={offering} onClose={() => setOffering(false)} />
    </View>
  );
}

function TradeRow({ trade }: { trade: Trade }) {
  const app = useApp();
  const env = useObserved(app.env);
  const inventory = useObserved(app.inventory);
  const p = usePalette();
  const t = useT();
  const me = env.user?.id;
  const title = (id: string, server: string | null | undefined) => (server ? server : (inventory.item(id)?.title ?? id));
  const offered = title(trade.offered_item_id, trade.offered_title);
  const detail = trade.requested_item_id ? t('{{0}} for {{1}}', { 0: offered, 1: title(trade.requested_item_id, trade.requested_title) }) : offered;
  return (
    <PixelFrame>
      <View style={{ gap: 8 }}>
        <Text style={[RetroType.headline, { color: p.ink }]}>{t(trade.status[0].toUpperCase() + trade.status.slice(1))}</Text>
        <Body size="subheadline">{detail}</Body>
        {trade.status === 'open' ? (
          <View style={{ flexDirection: 'row', gap: 16 }}>
            {trade.to_user_id === me ? (
              <>
                <TextButton title={t('Accept')} onPress={() => void app.trades.respond(trade, 'accept')} />
                <TextButton title={t('Decline')} onPress={() => void app.trades.respond(trade, 'decline')} />
              </>
            ) : null}
            {trade.from_user_id === me ? <TextButton title={t('Cancel trade')} destructive onPress={() => void app.trades.respond(trade, 'cancel')} /> : null}
          </View>
        ) : null}
      </View>
    </PixelFrame>
  );
}

function lookupMessage(error: unknown): string {
  if (isProblem(error) && (error.code === 'USER_NOT_FOUND' || error.code === 'VALIDATION_ERROR')) return error.title;
  return describeError(error);
}

function TradeOfferSheet({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const app = useApp();
  const inventory = useObserved(app.inventory);
  const trades = useObserved(app.trades);
  const t = useT();
  const [friendCode, setFriendCode] = useState('');
  const [offered, setOffered] = useState<string | null>(null);
  const [choice, setChoice] = useState<ReturnChoice>({ kind: 'unset' });
  const [theirItems, setTheirItems] = useState<TradableItem[]>([]);
  const [lookupNote, setLookupNote] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const generation = useRef(0);

  useEffect(() => {
    if (visible) {
      void app.inventory.reload();
      app.trades.clearOfferError();
    }
  }, [app, visible]);

  // Look up the other player's items whenever the code changes. Late answers for an old code are dropped.
  const changeCode = (raw: string) => {
    setFriendCode(raw);
    const code = raw.trim().toUpperCase();
    generation.current += 1;
    const mine = generation.current;
    setChoice({ kind: 'unset' });
    setTheirItems([]);
    setLookupNote(null);
    if (code.length < 6) return;
    setLookupNote(t('Looking up their items.'));
    app.env.client
      .tradableItems(code)
      .then((found) => {
        if (mine !== generation.current) return;
        setTheirItems(found);
        setLookupNote(found.length === 0 ? t('They have no items to trade.') : null);
      })
      .catch((error: unknown) => {
        if (mine !== generation.current) return;
        setLookupNote(t(lookupMessage(error)));
      });
  };

  const choiceKey = choice.kind === 'item' ? choice.id : choice.kind === 'gift' ? '__gift' : null;

  return (
    <Sheet
      fullScreen
      visible={visible}
      title={t('Offer a trade')}
      onClose={onClose}
      closeTitle={t('Close')}
      footer={
        <RetroButton
          title={t('Send')}
          busy={sending}
          disabled={sending || !canSendOffer(friendCode, offered, choice)}
          onPress={async () => {
            if (!offered || choice.kind === 'unset') return;
            setSending(true);
            const ok = await trades.offer(friendCode, offered, choice.kind === 'item' ? choice.id : null);
            setSending(false);
            if (ok) {
              changeCode('');
              setOffered(null);
              onClose();
            }
          }}
        />
      }>
      <PixelField title={t('Friend code')} value={friendCode} onChangeText={changeCode} autoCapitalize="characters" />
      <Title size="headline">{t('Offer')}</Title>
      {inventory.items.length === 0 ? (
        <Caption>{t('Nothing to attach')}</Caption>
      ) : (
        <ChoiceList options={inventory.items.map((item) => ({ key: item.id, value: item.id, label: item.title }))} selected={offered} onSelect={setOffered} />
      )}
      <Title size="headline">{t('Ask for')}</Title>
      <ChoiceList
        options={[
          ...theirItems.map((item) => ({ key: item.id, value: { kind: 'item', id: item.id } as ReturnChoice, label: item.title })),
          { key: '__gift', value: { kind: 'gift' } as ReturnChoice, label: t('Ask for nothing') },
        ]}
        selected={choiceKey}
        onSelect={setChoice}
      />
      {lookupNote ? <Caption>{lookupNote}</Caption> : null}
      {trades.offerError ? <ServerNotice message={trades.offerError} /> : null}
    </Sheet>
  );
}
