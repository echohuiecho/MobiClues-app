import { JPEGPreview } from '../../components/game';
import { Body, RetroButton, useT } from '../../components/retro';
import { Sheet } from '../../components/Sheet';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';
import { usePalette } from '../../theme/colors';

/** The photo kept in the outbox after a failed upload. Ports WaitingPhotoSheet. */
export function WaitingPhotoSheet({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const app = useApp();
  const play = useObserved(app.play);
  const t = useT();
  const p = usePalette();
  return (
    <Sheet visible={visible} title={t('Waiting photo')} onClose={onClose} closeTitle={t('Close')}>
      {play.waitingPhotoUri ? <JPEGPreview uri={play.waitingPhotoUri} height={280} /> : null}
      <Body secondary size="subheadline">
        {t(
          'This photo stayed on the phone because it did not reach the server. Sending it again uses the same attempt, so it is not scored twice.',
        )}
      </Body>
      <RetroButton
        title={t('Send it')}
        disabled={play.sendsArePaused}
        onPress={async () => {
          await play.resumeOutbox();
          onClose();
        }}
      />
      <RetroButton
        title={t('Remove from waiting')}
        fill={p.surface}
        labelColor={p.danger}
        disabled={play.sendsArePaused}
        onPress={async () => {
          await play.discardOutbox();
          onClose();
        }}
      />
    </Sheet>
  );
}
