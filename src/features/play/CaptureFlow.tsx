import { CameraView, useCameraPermissions } from 'expo-camera';
import * as ImagePicker from 'expo-image-picker';
import { useRef, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { SanitizedPhoto } from '../../api/types';
import { JPEGPreview } from '../../components/game';
import { Icon } from '../../components/Icon';
import { Body, PixelFrame, RetroButton, Title, Unavailable, useT } from '../../components/retro';
import { Sheet } from '../../components/Sheet';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';
import { usePalette } from '../../theme/colors';
import { RetroType } from '../../theme/type';

/** Camera → privacy review → send. Ports CaptureFlowView.swift. */
export function CaptureFlow() {
  const app = useApp();
  const play = useObserved(app.play);
  const t = useT();
  const step = play.captureStep;
  const close = () => play.set({ captureStep: null });

  return (
    <Sheet
      visible={step !== null}
      fullScreen
      title={t('Photograph')}
      onClose={close}
      closeTitle={t('Close')}
      scroll={step?.kind !== 'camera'}
      footer={
        step?.kind === 'reviewing' ? (
          <RetroButton
            title={t('Send to the curator')}
            testID="capture.send"
            disabled={play.sendsArePaused}
            onPress={() => play.submit(step.photo)}
          />
        ) : undefined
      }>
      {step?.kind === 'preparing' ? (
        <View style={{ minHeight: 300, alignItems: 'center', justifyContent: 'center', gap: 12 }}>
          <ActivityIndicator />
          <Body secondary>{t('Checking the photo')}</Body>
        </View>
      ) : null}
      {step?.kind === 'camera' ? <CameraPage /> : null}
      {step?.kind === 'reviewing' ? <Review photo={step.photo} /> : null}
      {step?.kind === 'rejected' ? (
        <View style={{ gap: 16 }}>
          {step.previewUri ? <JPEGPreview uri={step.previewUri} height={220} /> : null}
          <Unavailable
            title={t("This photo can't be sent")}
            description={step.message}
            action={<RetroButton compact title={t('Retake')} onPress={() => play.set({ captureStep: { kind: 'camera' } })} />}
          />
        </View>
      ) : null}
    </Sheet>
  );
}

function CameraPage() {
  const app = useApp();
  const t = useT();
  const p = usePalette();
  const insets = useSafeAreaInsets();
  const camera = useRef<CameraView>(null);
  const [permission, requestPermission] = useCameraPermissions();
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);

  const importPhoto = async () => {
    const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 1, exif: false });
    if (!result.canceled && result.assets[0]) await app.play.review(result.assets[0].uri, false);
  };

  const take = async () => {
    if (!camera.current || busy) return;
    setBusy(true);
    try {
      const shot = await camera.current.takePictureAsync({ quality: 1, exif: false, skipProcessing: false });
      if (shot) await app.play.review(shot.uri, true);
    } catch {
      app.play.set({ captureStep: { kind: 'rejected', message: t("That photo couldn't be read. Try taking it again."), previewUri: null } });
    } finally {
      setBusy(false);
    }
  };

  const granted = permission?.granted === true;

  return (
    <View style={{ flex: 1, backgroundColor: '#000' }}>
      {granted ? (
        <CameraView
          ref={camera}
          style={{ flex: 1 }}
          facing="back"
          onCameraReady={() => setReady(true)}
          accessibilityLabel={t('Camera preview')}
          accessibilityHint={t('Point the camera at an object, not a person.')}
        />
      ) : (
        <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24, gap: 16 }}>
          <Text style={[RetroType.body, { color: '#fff', textAlign: 'center' }]}>
            {permission === null
              ? t('Checking camera access…')
              : permission.canAskAgain
                ? t('MobiClues needs the camera to photograph objects. You can also import a photo.')
                : t('Camera access is off. Turn it on in Settings, or import a photo instead.')}
          </Text>
          {permission && permission.canAskAgain ? <RetroButton compact title={t('Allow camera')} onPress={() => void requestPermission()} /> : null}
        </View>
      )}
      <View style={{ position: 'absolute', top: 12, left: 12, right: 12 }} pointerEvents="none">
        <PixelFrame fill={p.surface} padding={8}>
          <View style={{ flexDirection: 'row', gap: 8, alignItems: 'center' }}>
            <Icon name="noPerson" color={p.ink} size={16} />
            <Text style={[RetroType.caption, { color: p.ink, flex: 1 }]}>{t('Objects only. Keep people and pets out of the frame.')}</Text>
          </View>
        </PixelFrame>
      </View>
      <View
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'space-evenly',
          paddingVertical: 16,
          paddingBottom: Math.max(insets.bottom, 16),
          backgroundColor: 'rgba(0,0,0,0.6)',
        }}>
        <Pressable accessibilityRole="button" accessibilityLabel={t('Import a photo')} onPress={() => void importPhoto()} style={{ alignItems: 'center', gap: 4, minWidth: 80 }}>
          <Icon name="library" color="#fff" size={28} />
          <Text style={[RetroType.caption, { color: '#fff' }]}>{t('Import a photo')}</Text>
        </Pressable>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={t('Take photo')}
          accessibilityHint={t('Captures the object in the frame.')}
          disabled={!granted || !ready || busy}
          onPress={() => void take()}
          style={{ width: 76, height: 76, borderRadius: 38, borderWidth: 5, borderColor: '#fff', alignItems: 'center', justifyContent: 'center', opacity: granted && ready ? 1 : 0.4 }}>
          {busy ? <ActivityIndicator color="#fff" /> : <View style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: '#fff' }} />}
        </Pressable>
        <View style={{ minWidth: 80 }} />
      </View>
    </View>
  );
}

function Review({ photo }: { photo: SanitizedPhoto }) {
  const app = useApp();
  const t = useT();
  const p = usePalette();
  const row = (label: string, value: string, ok: boolean) => (
    <View key={label} style={{ flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: 36 }}>
      <Icon name={ok ? 'check' : 'warning'} color={ok ? p.teal : p.accent} size={18} />
      <Text style={[RetroType.body, { color: p.ink, flex: 1 }]}>{label}</Text>
      <Text style={[RetroType.label, { color: p.ink }]}>{value}</Text>
    </View>
  );
  return (
    <View style={{ gap: 16 }}>
      <JPEGPreview uri={photo.uri} height={240} />
      <PixelFrame>
        <View style={{ gap: 4 }}>
          <Title size="headline">{t('On this phone')}</Title>
          {row(t('Location and camera details'), photo.checks.exif_stripped ? t('Removed') : t('Still present'), photo.checks.exif_stripped)}
          {row(
            t('Faces'),
            photo.checks.faces_checked ? String(photo.checks.faces_found) : t('Checked by the server'),
            true,
          )}
          {row(t('Personal information'), photo.checks.pii_checked ? t('Checked') : t('Checked by the server'), true)}
        </View>
      </PixelFrame>
      <Body secondary size="footnote">
        {t('The server checks for faces and personal information before the photo is scored. A rejected photo is not kept.')}
      </Body>
      <RetroButton
        title={t('Retake')}
        fill={p.surface}
        labelColor={p.ink}
        onPress={() => app.play.set({ captureStep: { kind: 'camera' } })}
      />
    </View>
  );
}
