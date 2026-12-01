import { useState } from 'react';
import { Text, TextInput, View } from 'react-native';

import { Body, PixelFrame, Screen, Title, useT } from '../components/retro';
import { useApp } from '../state/app';
import type { JournalEntry } from '../storage/outbox';
import { usePalette } from '../theme/colors';
import { RetroType } from '../theme/type';

/** Clues kept on the phone, in the order collected, each with a note. Ports JournalView. */
export default function Journal() {
  const app = useApp();
  const t = useT();
  // The journal is already in memory once the outbox has opened, so it reads synchronously.
  const [entries] = useState<JournalEntry[]>(() => app.env.outbox.clues(app.play.session?.id));

  return (
    <Screen>
      {entries.length === 0 ? (
        <>
          <Title>{t('No clues yet')}</Title>
          <Body secondary size="subheadline">
            {t('Clues stay on this phone, with any note you add.')}
          </Body>
        </>
      ) : (
        entries.map((entry) => (
          <PixelFrame key={entry.id}>
            <JournalRow entry={entry} save={(note) => void app.env.outbox.updateNote(entry.id, note)} />
          </PixelFrame>
        ))
      )}
    </Screen>
  );
}

function JournalRow({ entry, save }: { entry: JournalEntry; save: (note: string) => void }) {
  const t = useT();
  const p = usePalette();
  const [note, setNote] = useState(entry.note);
  return (
    <View style={{ gap: 6 }}>
      <Text style={[RetroType.footnote, { color: p.secondary }]}>{entry.clue.dimension}</Text>
      <Text style={[RetroType.label, { color: p.ink }]}>{entry.clue.text}</Text>
      {entry.itemTitle ? <Text style={[RetroType.subheadline, { color: p.secondary }]}>{entry.itemTitle}</Text> : null}
      <TextInput
        accessibilityLabel={t('Your note')}
        placeholder={t('Your note')}
        placeholderTextColor={p.secondary}
        value={note}
        onChangeText={setNote}
        onEndEditing={() => save(note)}
        multiline
        style={[RetroType.label, { color: p.ink, backgroundColor: p.paper, borderWidth: 2, borderColor: p.ink, padding: 10, minHeight: 44 }]}
      />
    </View>
  );
}
