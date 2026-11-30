import { Image } from 'expo-image';
import { useState } from 'react';
import { Modal, Pressable, Text, View, type ViewStyle } from 'react-native';
import Animated, { FadeIn } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { AgentName, Item, ItemOrigin, Message, Score, ScorePart, Tier, Trade } from '../api/types';
import { useApp } from '../state/app';
import { agentColor, alpha, tierColor, usePalette } from '../theme/colors';
import { RetroType } from '../theme/type';
import { Icon, type IconName } from './Icon';
import { PixelFrame, PixelMeter, TextButton, useT } from './retro';

export const TIER_TITLE: Record<Tier, string> = {
  U: 'Uncertain',
  N: 'Common',
  R: 'Uncommon',
  SR: 'Rare',
  SSR: 'Epic',
  UR: 'Unique',
};

const TIER_ICON: Record<Tier, IconName> = {
  U: 'question',
  N: 'circle',
  R: 'diamond',
  SR: 'starEmpty',
  SSR: 'star',
  UR: 'sparkles',
};

const AGENT_ICON: Record<AgentName, IconName> = {
  curator: 'eye',
  alchemist: 'flask',
  assessor: 'chart',
  tutor: 'cap',
  referee: 'seal',
  merchant: 'trade',
  guardian: 'shield',
};

export const ORIGIN_SPOKEN: Record<ItemOrigin, string> = {
  capture: 'photographed',
  fusion: 'fused',
  trade: 'traded',
  starter: 'starter',
};

export function formatScore(value: number): string {
  return value.toFixed(1);
}

export function spokenCard(item: Item, t: (k: string, v?: Record<string, unknown>) => string): string {
  const tier = item.score?.tier ?? t('unscored');
  const aggregate = item.score ? formatScore(item.score.aggregate) : t('none');
  return t('{{0}}, tier {{1}}, aggregate {{2}}, {{3}}', { 0: item.title, 1: tier, 2: aggregate, 3: t(ORIGIN_SPOKEN[item.origin]) });
}

export function TierBadge({ tier }: { tier: Tier }) {
  const p = usePalette();
  const t = useT();
  const color = tierColor(p, tier);
  return (
    <View
      accessible
      accessibilityLabel={`${tier}, ${t(TIER_TITLE[tier])}`}
      style={{
        flexDirection: 'row',
        alignSelf: 'flex-start',
        alignItems: 'center',
        gap: 6,
        paddingHorizontal: 8,
        paddingVertical: 4,
        borderWidth: 1.5,
        borderColor: color,
        backgroundColor: alpha(color, tier === 'UR' ? 0.4 : 0.25),
        borderRadius: tier === 'UR' ? 999 : 0,
      }}>
      <Icon name={TIER_ICON[tier]} color={color} size={14} />
      <Text style={[RetroType.captionBold, { color: p.ink }]}>{tier === 'U' ? '?' : tier}</Text>
      <Text style={[RetroType.caption, { color: p.ink }]}>{t(TIER_TITLE[tier])}</Text>
    </View>
  );
}

export function AgentTag({ agent }: { agent: AgentName }) {
  const p = usePalette();
  const color = agentColor(p, agent);
  const title = agent[0].toUpperCase() + agent.slice(1);
  return (
    <View
      accessible
      accessibilityLabel={title}
      style={{ flexDirection: 'row', alignSelf: 'flex-start', alignItems: 'center', gap: 6, paddingHorizontal: 8, paddingVertical: 4, backgroundColor: alpha(color, 0.18) }}>
      <Icon name={AGENT_ICON[agent]} color={color} size={14} />
      <Text style={[RetroType.captionBold, { color }]}>{title}</Text>
    </View>
  );
}

export function ScoreBars({ score }: { score: Score }) {
  const p = usePalette();
  const t = useT();
  const rows: [string, number][] = [
    ['Conceptual', score.conceptual],
    ['Cultural', score.cultural],
    ['Visual', score.visual],
    ['Aggregate', score.aggregate],
  ];
  return (
    <Animated.View entering={FadeIn.duration(600)} style={{ gap: 8 }}>
      {rows.map(([title, value]) => (
        <View key={title} style={{ gap: 4 }} accessible accessibilityLabel={`${t(title)} ${formatScore(value)}`}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Text style={[RetroType.body, { color: p.ink }]}>{t(title)}</Text>
            <Text style={[RetroType.label, { color: p.ink, fontVariant: ['tabular-nums'] }]}>{formatScore(value)}</Text>
          </View>
          <PixelMeter filled={Math.min(Math.max(value, 0), 10)} total={10} color={tierColor(p, score.tier)} />
        </View>
      ))}
    </Animated.View>
  );
}

export function ScorePartLines({ parts }: { parts: ScorePart[] | undefined }) {
  const p = usePalette();
  const t = useT();
  if (!parts || parts.length <= 1) return null;
  return (
    <View style={{ gap: 4 }}>
      {parts.map((part, index) => (
        <View key={`${part.label}-${index}`} style={{ flexDirection: 'row', gap: 8, alignItems: 'center' }}>
          <Text style={[RetroType.body, { color: p.ink, flex: 1 }]}>{part.label === 'overall' ? t('Overall') : part.label}</Text>
          <Text style={[RetroType.body, { color: p.ink }]}>{formatScore(part.score.aggregate)}</Text>
          {part.counted ? <Text style={[RetroType.footnote, { color: p.secondary }]}>{t('Counted')}</Text> : null}
        </View>
      ))}
    </View>
  );
}

export function RoundProgress({ round, maxRounds, clueLevel }: { round: number; maxRounds: number; clueLevel: number }) {
  const p = usePalette();
  const t = useT();
  const total = Math.max(maxRounds, 1);
  const level = Math.min(Math.max(clueLevel, 1), 5);
  return (
    <View style={{ gap: 10 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center' }} accessible accessibilityLabel={t('Round {{0}} of {{1}}', { 0: round, 1: total })}>
        <Text style={[RetroType.headline, { color: p.ink, flex: 1 }]}>{t('Round {{0}} of {{1}}', { 0: round, 1: total })}</Text>
        <View style={{ flexDirection: 'row', gap: 4 }}>
          {Array.from({ length: total }, (_, i) => (
            <View key={i} style={{ width: 12, height: 12, borderWidth: 2, borderColor: i < round ? p.accent : alpha(p.ink, 0.4), backgroundColor: i < round ? p.accent : 'transparent' }} />
          ))}
        </View>
      </View>
      <View style={{ gap: 4 }} accessible accessibilityLabel={`${t('Clue level')} ${level}/5`}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
          <Text style={[RetroType.caption, { color: p.ink }]}>{t('Clue level')}</Text>
          <Text style={[RetroType.captionBold, { color: p.ink }]}>{level}/5</Text>
        </View>
        <PixelMeter filled={level} total={5} color={p.teal} />
      </View>
    </View>
  );
}

/** An item picture from the server (with the bearer token) or the mock's card art. */
export function ItemArtwork({ path, height, style, interactive = false }: { path: string; height: number; style?: ViewStyle; interactive?: boolean }) {
  const app = useApp();
  const p = usePalette();
  const t = useT();
  const [full, setFull] = useState(false);
  const insets = useSafeAreaInsets();
  const source = app.env.client.imageSource(path);
  const picture = (
    <View style={[{ height, backgroundColor: alpha(p.ink, 0.12), borderWidth: 2, borderColor: p.ink, overflow: 'hidden' }, style]}>
      {source ? (
        <Image source={source} style={{ flex: 1 }} contentFit="cover" cachePolicy="disk" transition={150} accessibilityLabel={interactive ? t('Card image') : undefined} />
      ) : null}
    </View>
  );
  if (!interactive || !source) return picture;
  return (
    <>
      <Pressable accessibilityRole="imagebutton" accessibilityLabel={t('Card image')} onPress={() => setFull(true)}>
        {picture}
      </Pressable>
      <Modal visible={full} animationType="fade" onRequestClose={() => setFull(false)} supportedOrientations={['portrait', 'landscape']}>
        <View style={{ flex: 1, backgroundColor: '#000', paddingTop: insets.top }}>
          <View style={{ alignItems: 'flex-end', paddingHorizontal: 16 }}>
            <TextButton title={t('Done')} onPress={() => setFull(false)} color="#fff" />
          </View>
          <Image source={source} style={{ flex: 1 }} contentFit="contain" />
        </View>
      </Modal>
    </>
  );
}

/** A local sanitised JPEG, e.g. the photo waiting to be sent. */
export function JPEGPreview({ uri, height }: { uri: string; height: number }) {
  const p = usePalette();
  const t = useT();
  return (
    <View style={{ height, borderWidth: 2, borderColor: p.ink, backgroundColor: p.paper, overflow: 'hidden' }}>
      <Image source={{ uri }} style={{ flex: 1 }} contentFit="cover" accessibilityLabel={t('Photograph')} />
    </View>
  );
}

export function ItemCard({ item, selected = false, compact = false }: { item: Item; selected?: boolean; compact?: boolean }) {
  const p = usePalette();
  const t = useT();
  return (
    <PixelFrame stroke={selected ? p.accent : p.ink} padding={compact ? 8 : 10}>
      <View style={{ gap: 8 }}>
        <ItemArtwork path={item.image_url} height={compact ? 72 : 120} />
        <Text style={[compact ? RetroType.pixel(15, true) : RetroType.headline, { color: p.ink }]} numberOfLines={3}>
          {item.title}
        </Text>
        {!compact ? (
          <View style={{ gap: 4 }}>
            {item.score ? <TierBadge tier={item.score.tier} /> : null}
            <Text style={[RetroType.footnote, { color: p.secondary }]}>{t(ORIGIN_SPOKEN[item.origin])}</Text>
          </View>
        ) : null}
      </View>
      {selected ? (
        <View style={{ position: 'absolute', top: 6, right: 6 }}>
          <Icon name="check" color={p.accent} size={24} />
        </View>
      ) : null}
    </PixelFrame>
  );
}

export function MessageRow({ message, attachedItem, onOpenItem }: { message: Message; attachedItem?: Item; onOpenItem?: (id: string) => void }) {
  const p = usePalette();
  const t = useT();
  const fromUser = message.role === 'user';
  const itemId = message.attachment?.item_id;
  return (
    <View style={{ alignItems: fromUser ? 'flex-end' : 'flex-start', gap: 6 }}>
      {message.peer_number ? <Text style={[RetroType.captionBold, { color: p.secondary }]}>{t('Simulated peer {{0}}', { 0: message.peer_number })}</Text> : message.agent ? <AgentTag agent={message.agent} /> : fromUser ? <Text style={[RetroType.captionBold, { color: p.secondary }]}>{t('You')}</Text> : null}
      <View style={{ maxWidth: 540 }}>
        <PixelFrame shadow={false} padding={12} fill={fromUser ? alpha(p.mustard, 0.3) : p.surface}>
          <Text style={[RetroType.body, { color: p.ink }]} selectable>
            {message.text}
          </Text>
        </PixelFrame>
      </View>
      {itemId && onOpenItem ? (
        attachedItem ? (
          <Pressable accessibilityRole="button" accessibilityLabel={spokenCard(attachedItem, t)} onPress={() => onOpenItem(itemId)} style={{ width: 200 }}>
            <ItemCard item={attachedItem} compact />
          </Pressable>
        ) : (
          <TextButton title={t('Open attached item')} onPress={() => onOpenItem(itemId)} />
        )
      ) : null}
    </View>
  );
}

export function TradeCard({ trade }: { trade: Trade }) {
  const p = usePalette();
  const t = useT();
  return (
    <View style={{ padding: 10, backgroundColor: alpha(p.ink, 0.08), gap: 4 }} accessible>
      <Text style={[RetroType.captionBold, { color: p.ink }]}>{t('Trade {{0}}', { 0: t(trade.status) })}</Text>
      <Text style={[RetroType.body, { color: p.ink }]}>
        {trade.requested_item_id ? t('An item was offered in exchange.') : t('An item was offered.')}
      </Text>
    </View>
  );
}

export function Stars({ aggregate }: { aggregate: number }) {
  const p = usePalette();
  const t = useT();
  const count = Math.round(Math.min(Math.max(aggregate, 0), 10) / 2);
  return (
    <View style={{ flexDirection: 'row', gap: 4 }} accessible accessibilityLabel={t('Aggregate {{0}}', { 0: formatScore(aggregate) })}>
      {Array.from({ length: 5 }, (_, i) => (
        <Icon key={i} name={i < count ? 'star' : 'starEmpty'} color={i < count ? p.mustard : alpha(p.ink, 0.35)} size={18} />
      ))}
    </View>
  );
}
