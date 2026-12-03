import { useQuery } from '@tanstack/react-query';
import { router, Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { Alert, FlatList, Pressable, Text, TextInput, View } from 'react-native';

import { KeyboardViewport } from '../../../components/KeyboardLayout';
import { MessageRow, TradeCard } from '../../../components/game';
import { Icon } from '../../../components/Icon';
import { Loading, PixelField, RetroButton, TextButton, Unavailable, useT } from '../../../components/retro';
import { Sheet } from '../../../components/Sheet';
import { CaptureFlow } from '../../../features/play/CaptureFlow';
import { RoundHUD, TrackPicker, TurnProgress } from '../../../features/play/LearningSession';
import { TeachingTags } from '../../../features/play/TeachingTags';
import { FusionSheet, RoundDiscovery } from '../../../features/play/RoundDiscovery';
import { SessionLibrary } from '../../../features/play/SessionLibrary';
import { WaitingPhotoSheet } from '../../../features/play/WaitingPhotoSheet';
import { useApp } from '../../../state/app';
import type { ChatEntry } from '../../../state/chat';
import { useObserved } from '../../../state/observable';
import { alpha, usePalette } from '../../../theme/colors';
import { RetroType } from '../../../theme/type';

/** Tutoring exchange, item creation, item fusion and clue debrief within the active round. */
export default function ChatScreen() {
  const app = useApp();
  const env = useObserved(app.env);
  const chat = useObserved(app.chat);
  const play = useObserved(app.play);
  const inventory = useObserved(app.inventory);
  const p = usePalette();
  const t = useT();
  const { discuss } = useLocalSearchParams<{ discuss?: string }>();
  const list = useRef<FlatList<ChatEntry>>(null);
  const [waiting, setWaiting] = useState(false);
  const [view, setView] = useState<'library' | 'new' | 'chat' | 'desk'>('library');
  const session = play.session;
  const readOnly = !!session && session.status !== 'active';
  const showChat = view === 'desk' || (view === 'chat' && !!session);
  const showTags = view === 'chat' && !!session?.learning && env.showTeachingAnnotations && !env.accessBlock;
  const annotations = useQuery({
    queryKey: ['teaching-annotations', env.client.kind, env.prefs.serverURL, env.user?.id, session?.id, session?.version],
    enabled: showTags,
    queryFn: () => env.client.teachingAnnotations(session!.id),
    gcTime: 0,
  });
  const opened = () => {
    setPeers(false);
    setReflection(false);
    setView('chat');
  };
  const learning = play.session?.learning;
  const [peers, setPeers] = useState(false);
  const [reflection, setReflection] = useState(false);
  const [picking, setPicking] = useState(false);
  const [planning, setPlanning] = useState(false);
  const [guessing, setGuessing] = useState(false);

  const reload = useCallback(async () => {
    app.play.refreshOutbox();
    if (view === 'library' || view === 'new') return;
    await app.play.refreshSelectedSession();
    if (app.inventory.items.length === 0) await app.inventory.reload();
    await app.reloadChat();
  }, [app, view]);

  useFocusEffect(useCallback(() => {
    if (discuss && app.chat.attachedItemId === discuss) {
      setView('chat');
      router.setParams({ discuss: undefined });
    }
  }, [app, discuss]));

  // Reload now and every 15 s while the tab is in front.
  useFocusEffect(
    useCallback(() => {
      void reload();
      const timer = setInterval(() => void reload(), 15_000);
      return () => clearInterval(timer);
    }, [reload]),
  );

  const send = (text: string, itemId: string | null, action?: "debrief" | "close_round", plannedPair?: [string, string]) => {
    chat.set({ draft: '', attachedItemId: null });
    if (play.session) play.send(text, itemId, undefined, learning ? {
      action, planned_pair_ids: plannedPair, peers: learning.phase === 'discovery' && action !== 'close_round' && peers,
      reflection: learning.phase === 'discovery' && action !== 'close_round' && reflection,
    } : undefined);
    else chat.sendDesk(text, itemId);
    setPeers(false);
    setReflection(false);
  };

  const openItem = (id: string) => router.push({ pathname: '/inventory/[id]', params: { id } });
  const attached = chat.attachedItemId ? inventory.item(chat.attachedItemId) : undefined;
  const busy = play.sendsArePaused || chat.sending;
  const trimmed = chat.draft.trim();
  const needsReview = learning?.phase === 'discovery' && !learning.debriefed && learning.photos + learning.fusions > 0;
  const review = () => send(trimmed || t('How does my latest clue relate to my idea?'), null, 'debrief');

  const actions = session && !readOnly && <View style={{ gap: 6 }}>
    {learning && <RoundDiscovery session={session} open={() => {
      setPlanning(true);
      void inventory.reload();
    }} />}
    {needsReview && <RetroButton title={t('Review latest clue')} disabled={busy} onPress={review} />}
    {learning?.can_close && session.round_no !== 1 && <RetroButton
      title={t(session.round_no === 2 ? 'Start Round 3' : 'Continue to final selection')}
      disabled={busy} onPress={() => send(trimmed || t('Finish round'), null, 'close_round')} />}
    {!learning && <TextButton title={t('Photograph an object')} disabled={busy} onPress={() => play.beginCapture()} />}
    {learning?.phase === 'discovery' && <>
      <Text style={[RetroType.caption, { color: p.secondary }]}>{t('Optional questions remaining {{0}}', { 0: 3 - learning.questions })}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {chat.composerOpen && <><TextButton title={t(peers ? 'Peers on' : 'Invite simulated peers')} onPress={() => setPeers(!peers)} />
        <TextButton title={t(reflection ? 'Reflection on' : 'Invite reflection')} onPress={() => setReflection(!reflection)} /></>}
      </View>
    </>}
    {learning?.phase === 'final_submission' && <RetroButton title={t('Select a final item')} onPress={() => router.push('/inventory')} />}
    {play.outboxPending && <TextButton title={t('Waiting photo')} onPress={() => setWaiting(true)} />}
    {play.phase.kind === 'working' && <TurnProgress kind={play.phase.turn} startedAt={play.phase.startedAt} />}
  </View>;
  let transcript;
  if (chat.state.kind === 'loading') transcript = <Loading title={t('Loading the conversation')} />;
  else if (chat.state.kind === 'failed')
    transcript = (
      <Unavailable title={t("Chat didn't load")} description={chat.state.message} action={<TextButton title={t('Try again')} onPress={() => void reload()} />} />
    );
  else if (chat.state.kind === 'empty')
    transcript = <View style={{ padding: 12 }}>{actions}<Unavailable icon="bubble" title={t('No messages yet')} description={t('Photograph an object or ask the tutor.')} /></View>;
  else
    transcript = (
      <FlatList
        ref={list}
        data={chat.entries}
        ListFooterComponent={actions || undefined}
        keyboardShouldPersistTaps="handled"
        keyExtractor={(entry) => entry.id}
        contentContainerStyle={{ padding: 16, gap: 12, maxWidth: 760, width: '100%', alignSelf: 'center' }}
        onContentSizeChange={() => list.current?.scrollToEnd({ animated: false })}
        keyboardDismissMode="interactive"
        renderItem={({ item: entry }) =>
          entry.kind === 'message' ? (
            <View>
              <MessageRow
                message={entry.message}
                attachedItem={entry.message.attachment ? inventory.item(entry.message.attachment.item_id) : undefined}
                onOpenItem={openItem}
              />
              {showTags && annotations.data?.[entry.message.id] && <TeachingTags tags={annotations.data[entry.message.id]} />}
            </View>
          ) : (
            <TradeCard trade={entry.trade} />
          )
        }
      />
    );

  return (
    <View style={{ flex: 1, backgroundColor: p.paper }}>
      <Stack.Screen options={{ title: showChat && session?.title ? session.title : t('Chat'),
        headerLeft: () => view !== 'library' ? <TextButton title={t('Sessions')} disabled={busy || play.isStarting} onPress={() => setView('library')} /> : null,
        headerRight: () => showChat && session ? <Pressable hitSlop={10} accessibilityLabel={t('Session actions')} onPress={() =>
        Alert.alert(t('Session actions'), undefined, [
          { text: t('Clue history'), onPress: () => router.push('/journal') },
          ...(!learning ? [{ text: t('End session'), onPress: () => !busy && play.end() }] : []),
          { text: t('Cancel'), style: 'cancel' },
        ])}><Icon name="more" size={24} color={p.accent} /></Pressable>
        : view === 'library' && !session ? <TextButton title={t('Message the tutor')} onPress={() => setView('desk')} /> : null }} />
      {view === 'new' ? <TrackPicker onStarted={opened} /> : !showChat ? <SessionLibrary create={() => setView('new')} opened={opened} /> : <KeyboardViewport>
      {session && <RoundHUD session={session} />}
      {readOnly && <TextButton title={t('See the artifact')} disabled={play.isOpeningReveal} onPress={() => void play.showFinalReveal()} />}
      <View style={{ flex: 1 }}>{transcript}</View>
      {!readOnly && <View style={{ padding: 12, margin: 8, gap: 8, borderWidth: 2, borderColor: p.ink, backgroundColor: p.surface, maxWidth: 760, width: '96%', alignSelf: 'center' }}>
        {chat.sendError ? (
          <View style={{ flexDirection: 'row', gap: 6, alignItems: 'center' }}>
            <Icon name="warning" color={p.danger} size={14} />
            <Text style={[RetroType.footnote, { color: p.danger, flex: 1 }]}>{chat.sendError}</Text>
          </View>
        ) : null}
        {chat.composerOpen && (!learning || learning.phase === 'discovery') ? (
          <View style={{ flexDirection: 'row', gap: 12 }}>
            <TextButton title={t('Attach an item')} onPress={() => setPicking(true)} testID="chat.attach" />
            {!learning && <TextButton title={t('Make a guess')} disabled={!play.session} onPress={() => setGuessing(true)} testID="chat.guess" />}
          </View>
        ) : null}
        {attached ? (
          <View style={{ gap: 8 }}>
            <View style={{ flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12, paddingVertical: 8, backgroundColor: alpha(p.mustard, 0.25) }}>
              <Text numberOfLines={1} style={[RetroType.body, { color: p.ink, flex: 1 }]}>
                {attached.title}
              </Text>
              <Pressable accessibilityLabel={t('Remove attachment')} onPress={() => chat.set({ attachedItemId: null })} hitSlop={8}>
                <Icon name="close" color={p.ink} size={18} />
              </Pressable>
            </View>
            <View style={{ flexDirection: 'row', gap: 16 }}>
              <TextButton
                title={t('Ask about this')}
                disabled={busy}
                onPress={() => send(trimmed || t('What is this, and how is it used?'), attached.id)}
              />
              {play.session && !learning ? (
                <TextButton
                  title={t('Get a relevance score')}
                  disabled={play.sendsArePaused}
                  onPress={() => {
                    play.evaluate(attached.id, chat.draft ? chat.draft : null);
                    chat.set({ draft: '', attachedItemId: null });
                  }}
                />
              ) : null}
            </View>
          </View>
        ) : null}
        <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: 8 }}>
          <Pressable
            testID="chat.plus"
            accessibilityRole="button"
            accessibilityLabel={t('Add')}
            onPress={() => chat.set({ composerOpen: !chat.composerOpen })}
            style={{ width: 40, height: 40, borderWidth: 2, borderColor: p.ink, alignItems: 'center', justifyContent: 'center' }}>
            <Icon name="plus" color={p.ink} size={20} />
          </Pressable>
          <TextInput
            value={chat.draft}
            onChangeText={(draft) => chat.set({ draft })}
            placeholder={t('Message the tutor')}
            placeholderTextColor={p.secondary}
            accessibilityLabel={t('Message the tutor')}
            multiline
            style={[RetroType.body, { flex: 1, color: p.ink, minHeight: 40, maxHeight: 120, paddingHorizontal: 8, paddingVertical: 8 }]}
          />
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={t('Send')}
            disabled={busy || !trimmed || learning?.phase === 'final_submission' || (learning?.phase === 'discovery' && learning.questions >= 3 && !attached && !needsReview)}
            onPress={() => send(trimmed, chat.attachedItemId)}
            style={{ opacity: busy || !trimmed ? 0.4 : 1 }}>
            <Icon name="send" color={p.accent} size={34} />
          </Pressable>
        </View>
      </View>}
      {planning && session && !readOnly && <FusionSheet key={session.id + session.round_no} session={session}
        close={() => setPlanning(false)} closeRound={(text, pair) => send(text, null, 'close_round', pair)} />}
      <Sheet visible={picking} title={t('Attach an item')} onClose={() => setPicking(false)} closeTitle={t('Close')}>
        {inventory.items.length === 0 ? (
          <Unavailable icon="box" title={t('Nothing to attach')} />
        ) : (
          inventory.items.filter(item => !learning || item.discovery?.session_id === session?.id).map((item) => (
            <TextButton
              key={item.id}
              title={item.title}
              color={p.ink}
              onPress={() => {
                chat.set({ attachedItemId: item.id });
                setPicking(false);
              }}
            />
          ))
        )}
      </Sheet>
      </KeyboardViewport>}
      <CaptureFlow />
      <WaitingPhotoSheet visible={waiting} onClose={() => setWaiting(false)} />
      <GuessSheet visible={guessing} onClose={() => setGuessing(false)} />
    </View>
  );
}

function GuessSheet({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const app = useApp();
  const play = useObserved(app.play);
  const t = useT();
  const [text, setText] = useState('');
  const [reason, setReason] = useState('');
  const guess = text.trim();
  return (
    <Sheet
      fullScreen
      visible={visible}
      title={t('Guess')}
      onClose={onClose}
      closeTitle={t('Close')}
      footer={
        <RetroButton
          title={t('Submit')}
          testID="guess.submit"
          disabled={!guess || play.sendsArePaused}
          onPress={() => {
            const because = reason.trim();
            onClose();
            setText('');
            setReason('');
            play.guess(guess, because || null);
          }}
        />
      }>
      <PixelField title={t('Name the artifact')} value={text} onChangeText={setText} testID="guess.text" autoCapitalize="sentences" />
      <PixelField title={t('Why do you think so?')} value={reason} onChangeText={setReason} testID="guess.reason" multiline autoCapitalize="sentences" />
    </Sheet>
  );
}
