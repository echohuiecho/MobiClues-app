import { useState } from 'react';
import { Pressable, View } from 'react-native';

import type { Session } from '../../api/types';
import { ItemCard, spokenCard } from '../../components/game';
import { Body, Caption, PixelField, RetroButton, TextButton, useT } from '../../components/retro';
import { Sheet } from '../../components/Sheet';
import { useApp } from '../../state/app';
import { useObserved } from '../../state/observable';

const photoPrompts = [
  'Which object nearby fits your first idea? Photograph it and see what clue it earns.',
  'Look at the first clue. Which different object could test another interpretation?',
  'What feature have your first two objects missed? Find a third object that adds it.',
];

export function RoundDiscovery({ session, open }: { session: Session; open: () => void }) {
  const play = useObserved(useApp().play);
  const t = useT();
  const learning = session.learning;
  if (!learning || learning.phase !== 'discovery') return null;
  const first = session.round_no === 1;
  let prompt: string | undefined;
  if (first) {
    prompt = photoPrompts[learning.photos];
    if (!prompt) {
      prompt = learning.debriefed
        ? 'Which two objects would work together? Choose a pair and predict what it will show.'
        : 'Compare your latest clue with the earlier ones. What would you keep or change?';
    }
  } else if (session.round_no === 2 && !learning.fusions) {
    prompt = learning.planned_pair_ids
      ? 'Try the pair you predicted. What does its clue tell you about your idea?'
      : 'Which two objects could you combine to test your idea?';
  } else if (session.round_no === 3 && !learning.photos && !learning.fusions) {
    prompt = 'What would test your revised idea? Photograph another object or try a different pair.';
  }

  return <View style={{ gap: 4 }}>
    {prompt && <Body>{t(prompt)}</Body>}
    {(first ? learning.can_close : !learning.fusions) && <RetroButton
      title={t(first ? 'Choose two items for Round 2' : 'Fuse two items')} testID="chat.pair" disabled={play.sendsArePaused} onPress={open} />}
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 16 }}>
      {learning.photos < 5 && <TextButton title={t(first && learning.photos >= 3 ? 'Add an optional photo' : 'Photograph an object')} testID="chat.capture" disabled={play.sendsArePaused} onPress={() => play.beginCapture()} />}
      {first && <Caption>{t('Photos {{0}} / 5 · collect at least 3', { 0: learning.photos })}</Caption>}
    </View>
  </View>;
}

// Keep the native modal outside the virtualized transcript. Android resizes the
// list when the prediction field gains focus and can detach its footer.
export function FusionSheet({ session, close, closeRound }: {
  session: Session;
  close: () => void;
  closeRound: (text: string, ids: [string, string]) => void;
}) {
  const app = useApp();
  const play = useObserved(app.play);
  const inventory = useObserved(app.inventory);
  const t = useT();
  const [chosen, setChosen] = useState<string[]>(() =>
    session.round_no === 2 ? [...(session.learning?.planned_pair_ids ?? [])] : []);
  const [prediction, setPrediction] = useState('');
  const learning = session.learning;
  if (!learning || learning.phase !== 'discovery') return null;
  const first = session.round_no === 1;
  const items = inventory.items.filter(i => i.discovery?.session_id === session.id && (!first || i.origin === 'capture'));
  const pair = chosen.map(id => items.find(i => i.id === id)).filter(i => i !== undefined);
  const submit = () => {
    if (pair.length !== 2 || play.sendsArePaused) return;
    if (first) {
      if (!learning.can_close || !prediction.trim()) return;
      closeRound(t('My pair is {{0}} and {{1}}. My prediction is {{2}}', { 0: pair[0].title, 1: pair[1].title, 2: prediction.trim() }), [pair[0].id, pair[1].id]);
    } else play.fuse(pair[0].id, pair[1].id);
    close();
  };
  return (
    <Sheet fullScreen={first} visible title={t(first ? 'Plan my fusion' : 'Fuse two items')} closeTitle={t('Close')} onClose={close}
      footer={<RetroButton title={t(first ? 'Start Round 2' : 'Fuse these')} onPress={submit}
        disabled={play.sendsArePaused || pair.length !== 2 || (first && !prediction.trim())} />}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 12 }}>
        {items.map(item => (
          <Pressable key={item.id} accessibilityRole="button"
            accessibilityLabel={spokenCard(item, t)} accessibilityState={{ selected: chosen.includes(item.id) }}
            style={{ width: '47%' }}
            onPress={() => setChosen(ids => ids.includes(item.id) ? ids.filter(id => id !== item.id) : [...ids.slice(-1), item.id])}>
            <ItemCard item={item} selected={chosen.includes(item.id)} />
          </Pressable>
        ))}
      </View>
      {first && <PixelField title={t('What do you predict the pair will show?')} value={prediction} onChangeText={setPrediction} multiline />}
    </Sheet>
  );
}
