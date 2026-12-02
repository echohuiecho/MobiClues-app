import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import {
  Keyboard, Platform, ScrollView, TextInput, View,
  type KeyboardEvent, type KeyboardMetrics, type LayoutChangeEvent,
  type ScrollViewInstance, type ScrollViewProps, type ViewInstance, type ViewStyle,
} from 'react-native';

/** Reserve only the part of this screen or sheet that the native keyboard still covers. */
export function KeyboardViewport({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  const view = useRef<ViewInstance | null>(null);
  const keyboard = useRef<KeyboardMetrics | undefined>(undefined);
  const [bottom, setBottom] = useState(0);
  const measure = useCallback(() => {
    const frame = keyboard.current;
    if (!frame || !view.current) {
      setBottom(0);
      return;
    }
    const rect = view.current.getBoundingClientRect();
    let overlap = 0;
    if (frame.height > 0 && frame.screenX < rect.right && frame.screenX + frame.width > rect.left) {
      // A detached iPad keyboard can float above the bottom controls.
      if (Platform.OS !== 'ios' || frame.screenY + frame.height >= rect.bottom - 1) {
        overlap = Math.min(rect.height, Math.max(0, rect.bottom - frame.screenY));
      }
    }
    setBottom(overlap);
  }, []);
  useEffect(() => {
    if (Platform.OS === 'web') return;
    const ios = Platform.OS === 'ios';
    const show = (event: KeyboardEvent) => {
      keyboard.current = event.endCoordinates;
      Keyboard.scheduleLayoutAnimation(event);
      measure();
    };
    const hide = (event: KeyboardEvent) => {
      keyboard.current = undefined;
      Keyboard.scheduleLayoutAnimation(event);
      setBottom(0);
    };
    const subs = [
      Keyboard.addListener(ios ? 'keyboardWillShow' : 'keyboardDidShow', show),
      Keyboard.addListener(ios ? 'keyboardWillHide' : 'keyboardDidHide', hide),
    ];
    if (ios) subs.push(Keyboard.addListener('keyboardWillChangeFrame', show));
    keyboard.current = Keyboard.metrics() ?? undefined;
    measure();
    return () => subs.forEach(sub => sub.remove());
  }, [measure]);
  const onLayout = (event: LayoutChangeEvent) => {
    if (event.currentTarget && typeof event.currentTarget !== 'number') view.current = event.currentTarget;
    measure();
  };
  return <View ref={view} collapsable={false} onLayout={Platform.OS === 'web' ? undefined : onLayout}
    style={[{ flex: 1 }, style, { paddingBottom: bottom }]}>{children}</View>;
}

/** Scroll the focused field inside the visible form, accounting for a pinned footer. */
export function FormScrollView({ onLayout, onFocus, ...props }: ScrollViewProps) {
  const scroll = useRef<ScrollViewInstance>(null);
  const revealFocus = () => {
    if (Platform.OS === 'web') return;
    const host = scroll.current;
    const input = TextInput.State.currentlyFocusedInput();
    if (!host || !input || !host.contains(input)) return;
    const field = input.getBoundingClientRect();
    const viewport = host.getBoundingClientRect();
    if (viewport.height <= 0 || field.height > viewport.height) return;
    const delta = field.bottom > viewport.bottom ? field.bottom - viewport.bottom + 8
      : field.top < viewport.top ? field.top - viewport.top - 8 : 0;
    if (delta) scroll.current?.scrollTo({ y: Math.max(0, host.scrollTop + delta), animated: false });
  };
  return <ScrollView keyboardShouldPersistTaps="handled" {...props} ref={scroll}
    onFocus={event => { onFocus?.(event); revealFocus(); }}
    onLayout={event => { onLayout?.(event); revealFocus(); }} />;
}
