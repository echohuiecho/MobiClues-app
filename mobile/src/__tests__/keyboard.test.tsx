import { act } from 'react';
import { DeviceEventEmitter, Platform, StyleSheet, Text, TextInput, type KeyboardEvent } from 'react-native';
import { createRoot } from 'test-renderer';

import { Sheet } from '../components/Sheet';

jest.mock('react-native-safe-area-context', () => ({ useSafeAreaInsets: () => ({ top: 24, bottom: 24, left: 0, right: 0 }) }));
jest.mock('../components/retro', () => ({ TextButton: () => null }));

it.each(['android', 'ios'] as const)('keeps the form footer above the %s keyboard and releases the space on hide', async os => {
  jest.useRealTimers();
  const original = Platform.OS;
  Platform.OS = os;
  const root = createRoot();
  const keyboard = (y: number): KeyboardEvent => ({ duration: 0, easing: 'keyboard', endCoordinates: { screenX: 0, screenY: y, width: 390, height: 844 - y } });
  let height = 720;
  const top = 88;
  const target = { getBoundingClientRect: () => ({ left: 0, right: 390, top, bottom: top + height, height }) };
  const host = () => root.container.queryAll(n => typeof n.props.onLayout === 'function')[0];
  const layout = () => host().props.onLayout({ persist: () => {}, currentTarget: target, nativeEvent: { layout: { x: 0, y: 0, width: 390, height } } });
  const padding = () => Number(StyleSheet.flatten(host().props.style)?.paddingBottom ?? 0);
  try {
    await act(async () => root.render(<Sheet visible fullScreen title="Prediction" footer={<Text>Finish round</Text>}>
      <TextInput multiline />
    </Sheet>));
    await act(async () => layout());
    await act(async () => { DeviceEventEmitter.emit(os === 'ios' ? 'keyboardWillShow' : 'keyboardDidShow', keyboard(484)); });
    expect(top + height - padding()).toBe(484);
    height = 484 - top; // Some native containers also resize while the keyboard is open.
    await act(async () => layout());
    expect(padding()).toBe(0);
    height = 720;
    await act(async () => layout());
    expect(padding()).toBe(324);
    await act(async () => { DeviceEventEmitter.emit(os === 'ios' ? 'keyboardWillHide' : 'keyboardDidHide', keyboard(844)); });
    height = 720;
    await act(async () => layout());
    expect(padding()).toBe(0);
  } finally {
    await act(async () => root.unmount());
    DeviceEventEmitter.emit('keyboardDidHide', keyboard(844));
    Platform.OS = original;
  }
});
