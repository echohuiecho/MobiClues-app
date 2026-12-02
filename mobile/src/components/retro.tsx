import { Image } from 'expo-image';
import { Link, type Href } from 'expo-router';
import { type ReactNode, useCallback, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  type ScrollViewProps,
  StyleSheet,
  Text,
  TextInput,
  type TextInputProps,
  type TextStyle,
  View,
  type ViewStyle,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { FormScrollView, KeyboardViewport } from './KeyboardLayout';
import { appAudio } from '../audio/audio';
import { useTranslation } from '../i18n';
import { alpha, usePalette } from '../theme/colors';
import { RetroType, Spacing } from '../theme/type';
import { Icon, type IconName } from './Icon';

/** A card with a hard offset shadow, like `.pixelFrame()` in Retro.swift. */
export function PixelFrame({
  children,
  fill,
  stroke,
  shadow = true,
  style,
  padding = 14,
}: {
  children: ReactNode;
  fill?: string;
  stroke?: string;
  shadow?: boolean;
  style?: ViewStyle;
  padding?: number;
}) {
  const p = usePalette();
  return (
    <View style={[styles.frameWrap, shadow && { paddingRight: 3, paddingBottom: 3 }, style]}>
      {shadow ? <View style={[styles.frameShadow, { backgroundColor: alpha(stroke ?? p.ink, 0.85) }]} /> : null}
      <View
        style={[
          styles.frame,
          { backgroundColor: p.surface, borderColor: stroke ?? p.ink, padding },
          fill ? { backgroundColor: fill } : null,
        ]}>
        {children}
      </View>
    </View>
  );
}

export function RetroButton({
  title,
  onPress,
  disabled = false,
  fill,
  labelColor,
  busy = false,
  testID,
  compact = false,
}: {
  title: string;
  onPress: () => void;
  disabled?: boolean;
  fill?: string;
  labelColor?: string;
  busy?: boolean;
  testID?: string;
  compact?: boolean;
}) {
  const p = usePalette();
  const [pressed, setPressed] = useState(false);
  const offset = pressed ? 1 : 4;
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityState={{ disabled, busy }}
      disabled={disabled}
      onPressIn={() => {
        setPressed(true);
        if (!disabled) appAudio.play('tap');
      }}
      onPressOut={() => setPressed(false)}
      onPress={onPress}
      style={[{ opacity: disabled ? 0.6 : 1, paddingRight: 4, paddingBottom: 4 }, compact ? null : { alignSelf: 'stretch' }]}>
      <View style={{ position: 'absolute', backgroundColor: p.ink, left: offset, top: offset, right: 4 - offset, bottom: 4 - offset }} />
      <View
        style={[
          styles.button,
          compact && { paddingHorizontal: 14, paddingVertical: 10 },
          {
            backgroundColor: disabled ? p.tierN : (fill ?? p.accent),
            borderColor: p.ink,
            transform: [{ translateX: pressed ? 3 : 0 }, { translateY: pressed ? 3 : 0 }],
          },
        ]}>
        {busy ? (
          <ActivityIndicator color={labelColor ?? p.onAccent} />
        ) : (
          <Text style={[RetroType.label, { color: labelColor ?? p.onAccent, textAlign: 'center' }]}>{title}</Text>
        )}
      </View>
    </Pressable>
  );
}

export function TextButton({
  title,
  onPress,
  color,
  disabled,
  testID,
  destructive,
}: {
  title: string;
  onPress: () => void;
  color?: string;
  disabled?: boolean;
  testID?: string;
  destructive?: boolean;
}) {
  const p = usePalette();
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      disabled={disabled}
      onPress={onPress}
      hitSlop={8}
      style={{ minHeight: 44, justifyContent: 'center', opacity: disabled ? 0.5 : 1 }}>
      <Text style={[RetroType.label, { color: color ?? (destructive ? p.danger : p.accent) }]}>{title}</Text>
    </Pressable>
  );
}

/** Paper background with a readable column, like `.retroBackground().readableWidth()`. */
export function Screen({
  children,
  scroll = true,
  maxWidth = Spacing.readable,
  footer,
  ...rest
}: { children: ReactNode; scroll?: boolean; maxWidth?: number; footer?: ReactNode } & ScrollViewProps) {
  const p = usePalette();
  const insets = useSafeAreaInsets();
  const column: ViewStyle = { width: '100%', maxWidth, alignSelf: 'center', padding: Spacing.lg, gap: Spacing.lg };
  return (
    <KeyboardViewport style={{ backgroundColor: p.paper }}>
      {scroll ? (
        <FormScrollView contentContainerStyle={{ paddingBottom: 24 }} {...rest}>
          <View style={column}>{children}</View>
        </FormScrollView>
      ) : (
        <View style={[column, { flex: 1 }]}>{children}</View>
      )}
      {footer ? (
        <View
          style={{
            padding: Spacing.lg,
            paddingBottom: Math.max(insets.bottom, Spacing.lg),
            width: '100%',
            maxWidth,
            alignSelf: 'center',
            gap: Spacing.md,
          }}>
          {footer}
        </View>
      ) : null}
    </KeyboardViewport>
  );
}

export function Title({
  children,
  size = 'title',
  style,
  testID,
}: {
  children: ReactNode;
  size?: 'largeTitle' | 'title' | 'headline';
  style?: TextStyle;
  testID?: string;
}) {
  const p = usePalette();
  return (
    <Text testID={testID} style={[RetroType[size], { color: p.ink }, style]} accessibilityRole="header">
      {children}
    </Text>
  );
}

export function Body({ children, secondary, style, size = 'body' }: { children: ReactNode; secondary?: boolean; style?: TextStyle; size?: 'body' | 'subheadline' | 'footnote' | 'small' }) {
  const p = usePalette();
  return <Text style={[RetroType[size], { color: secondary ? p.secondary : p.ink }, style]}>{children}</Text>;
}

export function Caption({ children, style }: { children: ReactNode; style?: TextStyle }) {
  const p = usePalette();
  return <Text style={[RetroType.caption, { color: p.secondary }, style]}>{children}</Text>;
}

export function ServerNotice({ message }: { message: string }) {
  const p = usePalette();
  return (
    <PixelFrame fill={alpha(p.mustard, 0.35)}>
      <View style={{ flexDirection: 'row', gap: 10, alignItems: 'flex-start' }}>
        <Icon name="warning" color={p.accent} />
        <Text style={[RetroType.subheadline, { color: p.ink, flex: 1 }]}>{message}</Text>
      </View>
    </PixelFrame>
  );
}

export function PixelField({
  title,
  value,
  onChangeText,
  secure,
  testID,
  multiline,
  ...rest
}: { title: string; value: string; onChangeText: (text: string) => void; secure?: boolean; testID?: string } & TextInputProps) {
  const p = usePalette();
  return (
    <View style={{ gap: 6 }}>
      <Text style={[RetroType.caption, { color: p.secondary }]}>{title}</Text>
      <TextInput
        testID={testID}
        accessibilityLabel={title}
        value={value}
        onChangeText={onChangeText}
        secureTextEntry={secure}
        autoCapitalize="none"
        autoCorrect={false}
        placeholder={title}
        placeholderTextColor={p.secondary}
        multiline={multiline}
        style={[
          RetroType.label,
          {
            color: p.ink,
            backgroundColor: p.paper,
            borderColor: p.ink,
            borderWidth: 2,
            padding: 12,
            minHeight: multiline ? 88 : undefined,
            textAlignVertical: multiline ? 'top' : 'center',
          },
        ]}
        {...rest}
      />
    </View>
  );
}

export function PixelDestination({ title, icon, detail, href }: { title: string; icon: IconName; detail?: string; href: Href }) {
  const p = usePalette();
  return (
    <Link href={href} asChild>
      <Pressable accessibilityRole="link">
        <PixelFrame>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
            <Icon name={icon} color={p.accent} size={22} />
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={[RetroType.headline, { color: p.ink }]}>{title}</Text>
              {detail ? <Text style={[RetroType.footnote, { color: p.secondary }]}>{detail}</Text> : null}
            </View>
            <Icon name="chevron" color={p.ink} size={14} />
          </View>
        </PixelFrame>
      </Pressable>
    </Link>
  );
}

/** A row of square blocks, filled up to `filled`. */
export function PixelMeter({ filled, total, color }: { filled: number; total: number; color?: string }) {
  const p = usePalette();
  const count = Math.max(total, 1);
  return (
    <View style={{ flexDirection: 'row', gap: 3 }} accessible={false} importantForAccessibility="no-hide-descendants">
      {Array.from({ length: count }, (_, i) => (
        <View
          key={i}
          style={{
            flex: 1,
            height: 10,
            backgroundColor: i < Math.round(filled) ? (color ?? p.accent) : alpha(p.ink, 0.12),
            borderWidth: 1,
            borderColor: alpha(p.ink, 0.6),
          }}
        />
      ))}
    </View>
  );
}

export function Toggle({ label, value, onValueChange, disabled }: { label: string; value: boolean; onValueChange: (v: boolean) => void; disabled?: boolean }) {
  const p = usePalette();
  return (
    <Pressable
      accessibilityRole="switch"
      accessibilityState={{ checked: value, disabled }}
      disabled={disabled}
      onPress={() => onValueChange(!value)}
      style={{ flexDirection: 'row', alignItems: 'center', minHeight: 44, gap: 12, opacity: disabled ? 0.5 : 1 }}>
      <Text style={[RetroType.body, { color: p.ink, flex: 1 }]}>{label}</Text>
      <View style={{ width: 48, height: 26, borderWidth: 2, borderColor: p.ink, backgroundColor: value ? p.teal : p.paper, justifyContent: 'center' }}>
        <View style={{ width: 18, height: 18, marginLeft: value ? 24 : 2, backgroundColor: value ? p.paper : p.ink }} />
      </View>
    </Pressable>
  );
}

/** A segmented control in the pixel style. */
export function Segmented<T extends string>({
  options,
  value,
  onChange,
  testID,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  testID?: string;
}) {
  const p = usePalette();
  return (
    <View testID={testID} style={{ flexDirection: 'row', borderWidth: 2, borderColor: p.ink }} accessibilityRole="tablist">
      {options.map((option, index) => {
        const selected = option.value === value;
        return (
          <Pressable
            key={option.value}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            onPress={() => {
              appAudio.play('tap');
              onChange(option.value);
            }}
            style={{
              flex: 1,
              minHeight: 40,
              alignItems: 'center',
              justifyContent: 'center',
              backgroundColor: selected ? p.accent : p.surface,
              borderLeftWidth: index === 0 ? 0 : 2,
              borderColor: p.ink,
            }}>
            <Text style={[RetroType.label, { color: selected ? p.onAccent : p.ink }]}>{option.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/** A small option list for pickers, shown inline. */
export function ChoiceList<T>({
  options,
  selected,
  onSelect,
}: {
  options: { key: string; value: T; label: string }[];
  selected: string | null;
  onSelect: (value: T) => void;
}) {
  const p = usePalette();
  return (
    <View style={{ borderWidth: 2, borderColor: p.ink }}>
      {options.map((option, index) => {
        const isSelected = option.key === selected;
        return (
          <Pressable
            key={option.key}
            accessibilityRole="radio"
            accessibilityState={{ selected: isSelected }}
            onPress={() => onSelect(option.value)}
            style={{
              flexDirection: 'row',
              alignItems: 'center',
              minHeight: 44,
              paddingHorizontal: 12,
              gap: 8,
              borderTopWidth: index === 0 ? 0 : 1,
              borderColor: alpha(p.ink, 0.4),
              backgroundColor: isSelected ? alpha(p.mustard, 0.25) : p.surface,
            }}>
            <Text style={[RetroType.body, { color: p.ink, flex: 1 }]}>{option.label}</Text>
            {isSelected ? <Icon name="check" color={p.accent} size={18} /> : null}
          </Pressable>
        );
      })}
    </View>
  );
}

export function Loading({ title }: { title: string }) {
  const p = usePalette();
  return (
    <View style={{ flex: 1, minHeight: 200, alignItems: 'center', justifyContent: 'center', gap: 12, backgroundColor: p.paper }}>
      <ActivityIndicator color={p.accent} />
      <Text style={[RetroType.subheadline, { color: p.secondary }]}>{title}</Text>
    </View>
  );
}

export function Unavailable({
  title,
  description,
  icon = 'warning',
  art,
  action,
}: {
  title: string;
  description?: string;
  icon?: IconName;
  art?: number;
  action?: ReactNode;
}) {
  const p = usePalette();
  return (
    <View style={{ flex: 1, minHeight: 240, alignItems: 'center', justifyContent: 'center', padding: 24, gap: 12 }}>
      {art ? (
        <View style={{ borderWidth: 2, borderColor: p.ink }}>
          <Image source={art} style={{ width: 140, height: 140 }} contentFit="cover" accessible={false} />
        </View>
      ) : (
        <Icon name={icon} color={p.secondary} size={40} />
      )}
      <Text style={[RetroType.title, { color: p.ink, textAlign: 'center' }]}>{title}</Text>
      {description ? <Text style={[RetroType.subheadline, { color: p.secondary, textAlign: 'center' }]}>{description}</Text> : null}
      {action}
    </View>
  );
}

export type Translate = (key: string, values?: Record<string, unknown>) => string;

/** `t(englishSource, { 0: value })`. Keys are the English text, as in Localizable.xcstrings. */
export function useT(): Translate {
  const { t } = useTranslation();
  return useCallback<Translate>((key, values) => t(key, values ?? {}), [t]);
}

const styles = StyleSheet.create({
  frameWrap: { position: 'relative' },
  frameShadow: { position: 'absolute', left: 3, top: 3, right: 0, bottom: 0 },
  frame: { borderWidth: 2 },
  button: {
    minHeight: 44,
    paddingHorizontal: 20,
    paddingVertical: 14,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
