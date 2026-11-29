import type { ReactNode } from 'react';
import { KeyboardAvoidingView, Modal, Platform, ScrollView, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { usePalette } from '../theme/colors';
import { RetroType } from '../theme/type';
import { TextButton } from './retro';

/** A titled modal sheet with a close button and an optional pinned footer. */
export function Sheet({
  visible,
  title,
  onClose,
  closeTitle,
  children,
  footer,
  fullScreen = false,
  trailing,
  scroll = true,
}: {
  visible: boolean;
  title: string;
  onClose?: () => void;
  closeTitle?: string;
  children: ReactNode;
  footer?: ReactNode;
  fullScreen?: boolean;
  trailing?: ReactNode;
  scroll?: boolean;
}) {
  const p = usePalette();
  const insets = useSafeAreaInsets();
  const padTop = fullScreen || Platform.OS === 'android' ? insets.top : 0;
  return (
    <Modal
      visible={visible}
      animationType="slide"
      presentationStyle={fullScreen ? 'fullScreen' : 'pageSheet'}
      onRequestClose={onClose}
      supportedOrientations={['portrait', 'landscape']}>
      <KeyboardAvoidingView style={{ flex: 1, backgroundColor: p.paper }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={{ paddingTop: padTop + 8, paddingHorizontal: 16, flexDirection: 'row', alignItems: 'center', minHeight: 52 }}>
          <View style={{ flex: 1 }}>{onClose && closeTitle ? <TextButton title={closeTitle} onPress={onClose} /> : null}</View>
          <Text style={[RetroType.headline, { color: p.ink, textAlign: 'center' }]} accessibilityRole="header">
            {title}
          </Text>
          <View style={{ flex: 1, alignItems: 'flex-end' }}>{trailing}</View>
        </View>
        {scroll ? (
          <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 16, maxWidth: 720, width: '100%', alignSelf: 'center' }}>
            {children}
          </ScrollView>
        ) : (
          <View style={{ flex: 1 }}>{children}</View>
        )}
        {footer ? (
          <View style={{ padding: 16, paddingBottom: Math.max(insets.bottom, 16), gap: 12, maxWidth: 720, width: '100%', alignSelf: 'center' }}>{footer}</View>
        ) : null}
      </KeyboardAvoidingView>
    </Modal>
  );
}
