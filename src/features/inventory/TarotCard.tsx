import { Image } from 'expo-image';
import { useEffect } from 'react';
import { Modal, Pressable, ScrollView, Text, useWindowDimensions, View } from 'react-native';
import { Gesture, GestureDetector, GestureHandlerRootView } from 'react-native-gesture-handler';
import Animated, {
  interpolate,
  ReduceMotion,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withSpring,
} from 'react-native-reanimated';

import type { Item } from '../../api/types';
import { appAudio } from '../../audio/audio';
import { ItemArtwork, ORIGIN_SPOKEN, Stars, TierBadge } from '../../components/game';
import { Icon } from '../../components/Icon';
import { RetroButton, TextButton, useT } from '../../components/retro';
import { usePalette } from '../../theme/colors';
import { RetroType } from '../../theme/type';

const NUMERAL = { U: '?', N: 'I', R: 'II', SR: 'III', SSR: 'IV', UR: 'V' } as const;

/**
 * A card that flips from its back on open and spins when dragged. Ports TarotCard.swift
 * with Reanimated in place of rotation3DEffect.
 */
export function TarotCardOverlay({ item, expand, close }: { item: Item; expand: () => void; close: () => void }) {
  const p = usePalette();
  const t = useT();
  const reduceMotion = useReducedMotion();
  const { width: screenWidth } = useWindowDimensions();
  const cardWidth = Math.min(screenWidth >= 700 ? 360 : 290, screenWidth - 32);
  const cardHeight = cardWidth * 1.75;

  // `flip` goes 180 → 0 on open. `yaw` is the player's spin; multiples of 360 show the face.
  const flip = useSharedValue(reduceMotion ? 0 : 180);
  const yaw = useSharedValue(0);
  const tilt = useSharedValue(0);
  const start = useSharedValue(0);

  useEffect(() => {
    appAudio.play('tarot');
    flip.value = withSpring(0, { duration: 700, reduceMotion: ReduceMotion.System });
  }, [flip]);

  const pan = Gesture.Pan()
    .enabled(!reduceMotion)
    .minDistance(8)
    .onBegin(() => {
      start.value = yaw.value;
    })
    .onUpdate((event) => {
      yaw.value = start.value + event.translationX * 0.6;
      tilt.value = Math.min(Math.max(-event.translationY * 0.25, -25), 25);
    })
    .onEnd((event) => {
      const flung = start.value + (event.translationX + event.velocityX * 0.2) * 0.6;
      yaw.value = withSpring(Math.round(flung / 180) * 180, { duration: 500 });
      tilt.value = withSpring(0);
    });

  const faceStyle = useAnimatedStyle(() => {
    const angle = flip.value + yaw.value;
    const visible = Math.cos((angle * Math.PI) / 180) > 0;
    return {
      opacity: visible ? 1 : 0,
      transform: [{ perspective: 900 }, { rotateX: `${tilt.value}deg` }, { rotateY: `${angle}deg` }],
    };
  });

  const backStyle = useAnimatedStyle(() => {
    const angle = flip.value + yaw.value - 180;
    const visible = Math.cos((angle * Math.PI) / 180) > 0;
    return {
      opacity: visible ? 1 : 0,
      transform: [{ perspective: 900 }, { rotateX: `${tilt.value}deg` }, { rotateY: `${angle}deg` }],
    };
  });

  const turnToFace = () => {
    yaw.value = withSpring(Math.round((yaw.value + 180) / 360) * 360, { duration: 500 });
  };

  const hintStyle = useAnimatedStyle(() => ({ opacity: interpolate(flip.value, [0, 180], [1, 0]) }));

  return (
    <Modal transparent visible animationType="none" onRequestClose={close} supportedOrientations={['portrait', 'landscape']}>
      <GestureHandlerRootView style={{ flex: 1 }}>
        <Pressable style={{ flex: 1, backgroundColor: 'rgba(0,0,0,0.55)' }} onPress={close} accessibilityLabel={t('Close card')} accessibilityRole="button">
          <ScrollView contentContainerStyle={{ flexGrow: 1, alignItems: 'center', justifyContent: 'center', padding: 16, gap: 12 }}>
            <GestureDetector gesture={pan}>
              <View style={{ width: cardWidth, minHeight: cardHeight }}>
                <Animated.View style={[{ position: 'absolute', width: cardWidth, height: cardHeight, backfaceVisibility: 'hidden' }, backStyle]}>
                  <Pressable onPress={turnToFace} style={{ flex: 1 }} accessibilityLabel={t('Turn the card over')}>
                    <Image source={require('../../../assets/images/ArtCardBack.png')} style={{ flex: 1, borderWidth: 3, borderColor: p.ink }} contentFit="cover" />
                  </Pressable>
                </Animated.View>
                <Animated.View testID="tarot.card" style={[{ width: cardWidth, minHeight: cardHeight, backfaceVisibility: 'hidden' }, faceStyle]}>
                  <Pressable onPress={() => undefined} style={{ flex: 1 }}>
                    <View style={{ flex: 1, paddingRight: 5, paddingBottom: 5 }}>
                      <View style={{ position: 'absolute', left: 5, top: 5, right: 0, bottom: 0, backgroundColor: p.ink }} />
                      <View style={{ flex: 1, backgroundColor: p.surface, borderWidth: 6, borderColor: p.mustard, padding: 3 }}>
                        <View style={{ flex: 1, borderWidth: 1.5, borderColor: p.ink, padding: 14, gap: 10, alignItems: 'center' }}>
                          <View style={{ flexDirection: 'row', alignSelf: 'stretch', alignItems: 'center' }}>
                            <Text style={[RetroType.title, { color: p.ink, flex: 1 }]}>{item.score ? NUMERAL[item.score.tier] : '0'}</Text>
                            {item.score ? <TierBadge tier={item.score.tier} /> : null}
                          </View>
                          <View style={{ alignSelf: 'stretch', borderTopLeftRadius: cardWidth, borderTopRightRadius: cardWidth, overflow: 'hidden' }}>
                            <ItemArtwork path={item.image_url} height={screenWidth >= 700 ? 240 : 170} style={{ borderTopLeftRadius: cardWidth, borderTopRightRadius: cardWidth }} />
                          </View>
                          <Text style={[RetroType.title, { color: p.ink, textAlign: 'center' }]} accessibilityRole="header">
                            {item.title}
                          </Text>
                          <Text style={[RetroType.caption, { color: p.secondary }]}>{t(ORIGIN_SPOKEN[item.origin])}</Text>
                          <Text style={[RetroType.subheadline, { color: p.ink, textAlign: 'center' }]} numberOfLines={3}>
                            {item.description}
                          </Text>
                          {item.score ? <Stars aggregate={item.score.aggregate} /> : null}
                          <View style={{ flex: 1 }} />
                          <View style={{ flexDirection: 'row', gap: 12, alignItems: 'center' }}>
                            <TextButton title={t('Close card')} onPress={close} color={p.ink} />
                            <RetroButton compact title={t('Expand')} onPress={expand} testID="tarot.expand" />
                          </View>
                        </View>
                      </View>
                    </View>
                  </Pressable>
                </Animated.View>
              </View>
            </GestureDetector>
            {!reduceMotion ? (
              <Animated.View style={[{ flexDirection: 'row', gap: 6, alignItems: 'center' }, hintStyle]} importantForAccessibility="no-hide-descendants">
                <Icon name="trade" color="rgba(255,255,255,0.8)" size={14} />
                <Text style={[RetroType.caption, { color: 'rgba(255,255,255,0.8)' }]}>{t('Drag to turn the card')}</Text>
              </Animated.View>
            ) : null}
          </ScrollView>
        </Pressable>
      </GestureHandlerRootView>
    </Modal>
  );
}
