import { endpointURL, validatedServerURL } from '../api/client';
import { keyFrom } from '../api/idempotency';
import { LiveApiClient } from '../api/live';
import { MockApiClient } from '../api/mock';
import { sortedChecks } from '../api/multipart';
import { Problem } from '../api/problem';
import { immediateRetry, TransportError } from '../api/retry';
import type { SanitizedPhoto } from '../api/types';
import { MemorySession } from '../auth/session';
import { MemoryStateFile, Outbox } from '../storage/outbox';

// Ports NetworkingTests.swift.

const photo: SanitizedPhoto = {
  uri: 'file:///cache/photo.jpg',
  width: 640,
  height: 480,
  sha256: 'abc123',
  checks: {
    exif_stripped: true,
    faces_checked: false,
    faces_found: 0,
    pii_checked: false,
    client_version: '1.0.0',
    sanitize_ms: 12,
  },
};

describe('URLs', () => {
  it('joins a base URL without doubling or encoding slashes', () => {
    expect(endpointURL('http://mac.local:8000/', '/v1/sessions/abc/turns/capture')).toBe('http://mac.local:8000/v1/sessions/abc/turns/capture');
    expect(endpointURL('http://h:8000', 'v1/inventory', { cursor: 'n x', after: null })).toBe('http://h:8000/v1/inventory?cursor=n%20x');
  });

  it('accepts only http and https server addresses', () => {
    expect(validatedServerURL(' http://192.168.1.20:8000/ ')).toBe('http://192.168.1.20:8000');
    expect(validatedServerURL('https://pc.tail1234.ts.net')).toBe('https://pc.tail1234.ts.net');
    expect(validatedServerURL('192.168.1.20:8000')).toBeNull();
    expect(validatedServerURL('ftp://host')).toBeNull();
  });

  it('sends client checks with sorted keys', () => {
    expect(Object.keys(sortedChecks(photo.checks))).toEqual([...Object.keys(photo.checks)].sort());
  });
});

describe('mock server', () => {
  it('lets an admin create a player who can sign in elsewhere', async () => {
    const mock = new MockApiClient();
    mock.grantAdmin();
    await mock.createPlayer('Ada Lovelace', 'Ada@Example.com', 'harbour-key');
    await expect(mock.createPlayer('Ada again', 'ada@example.com', 'harbour-key')).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });
    await expect(mock.createPlayer('Short', 'short@example.com', 'pw')).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });
    await expect(mock.login('ada@example.com', 'wrong')).rejects.toMatchObject({ code: 'UNAUTHORIZED' });
    const auth = await mock.login(' ADA@example.com ', 'harbour-key');
    expect(auth.user.display_name).toBe('Ada Lovelace');
    expect(auth.user.role).toBe('user');
  });

  it('keeps the chosen difficulty', async () => {
    const mock = new MockApiClient();
    const session = await mock.startSession('street-life', 'easy', keyFrom('k-start'));
    expect(session.difficulty).toBe('easy');
  });

  it('replays a capture sent twice with the same key, and rejects a stale version', async () => {
    const mock = new MockApiClient();
    const session = await mock.startSession('food-culture', 'hard', keyFrom('k1'));
    const first = await mock.capture(session.id, photo, session.version, keyFrom('cap-1'));
    const again = await mock.capture(session.id, photo, session.version, keyFrom('cap-1'));
    expect(again).toEqual(first);
    expect(first.session.round_no).toBe(2);
    await expect(mock.capture(session.id, photo, session.version, keyFrom('cap-2'))).rejects.toMatchObject({ code: 'VERSION_CONFLICT' });
    await expect(mock.capture(session.id, { ...photo, sha256: 'other' }, first.session.version, keyFrom('cap-1'))).rejects.toMatchObject({
      code: 'IDEMPOTENCY_KEY_REUSED',
    });
  });

  it('resumes the learning probes and closes a debriefed round once', async () => {
    const mock = new MockApiClient();
    const session = await mock.startSession('food-culture', null, keyFrom('learning'), 'learning_v1');
    const id = session.id;
    expect(session.learning?.phase).toBe('opening_probes');
    expect((await mock.inventory(null)).items).toEqual([]);
    await mock.sendMessage(id, 'It holds grain.', null, keyFrom('first'));
    await mock.sendMessage(id, 'People need to measure their stores.', null, keyFrom('conceptual'));
    expect((await mock.session(id)).learning?.phase).toBe('opening_probes');
    await mock.sendMessage(id, 'I could sort it.', null, keyFrom('second'));
    expect((await mock.session(id)).learning?.phase).toBe('discovery');
    const one = await mock.capture(id, photo, 4, keyFrom('one'));
    await expect(mock.capture(id, photo, one.session.version, keyFrom('duplicate')))
      .rejects.toMatchObject({ status: 409 });
    const two = await mock.capture(id, { ...photo, sha256: 'second' }, one.session.version, keyFrom('two'));
    await mock.capture(id, { ...photo, sha256: 'third' }, two.session.version, keyFrom('three'));
    const options = { peers: true, reflection: true } as const;
    const response = await mock.sendMessage(id, 'Compare the clue.', null, keyFrom('debrief'), options);
    expect((await mock.session(id)).learning).toMatchObject({ can_close: true, questions: 0 });
    expect(response.filter(m => m.entry_type === 'simulated_peer').map(m => m.peer_number)).toEqual([1, 2]);
    expect(await mock.sendMessage(id, 'Compare the clue.', null, keyFrom('debrief'), options)).toEqual(response);
    const pair: [string, string] = [one.item!.id, two.item!.id];
    await mock.sendMessage(id, 'I predict the pair could hold grain.', null, keyFrom('close'), {
      action: 'close_round', planned_pair_ids: pair,
    });
    expect((await mock.session(id)).learning?.planned_pair_ids).toEqual(pair);
    expect((await mock.session(id)).round_no).toBe(2);
    await expect(mock.submitFinal(id, one.item!.id, (await mock.session(id)).version, keyFrom('early'))).rejects.toMatchObject({status:409});
  });

  it('keeps target choices with educators and pins the choice when a learning session starts', async () => {
    const mock = new MockApiClient();
    await expect(mock.trackSettings()).rejects.toMatchObject({ status: 403 });
    await expect(mock.setTrackAssignment('history', null)).rejects.toMatchObject({ status: 403 });
    mock.grantAdmin();
    const draft = await mock.createArtifact({ theme: 'food-culture', criteria: 'A new reading' });
    await expect(mock.setTrackAssignment('food-culture', draft.id)).rejects.toMatchObject({ status: 422 });
    await mock.updateArtifact(draft.id, { name_en: 'Demo kettle', clue_ladder: ['Water changes inside me.'] });
    await mock.linkArtifactImage(draft.id, 'https://example.org/kettle.jpg');
    await mock.publishArtifact(draft.id);
    expect((await mock.trackSettings())[0].targets).toHaveLength(2);
    await mock.setTrackAssignment('food-culture', draft.id);
    const start = (key: string) => mock.startSession('food-culture', null, keyFrom(key), 'learning_v1');
    const fixed = await start('fixed');
    expect(fixed.current_clue?.text).toBe('Water changes inside me.');
    expect((await mock.messages(fixed.id, null)).items[0].text).toBe(draft.pedagogy?.recall);
    await mock.updateArtifact(draft.id, { pedagogy: { ...draft.pedagogy!, conceptual: 'How does heat change water?' } });
    await mock.publishArtifact(draft.id);
    await mock.setTrackAssignment('food-culture', null);
    expect(await start('fixed')).toEqual(fixed);
    const next = await start('auto');
    expect(next.current_clue?.text).not.toBe(fixed.current_clue?.text);
    expect(await mock.session(fixed.id)).toEqual(fixed);
    const followup = await mock.sendMessage(fixed.id, 'Cooking', null, keyFrom('reply'));
    expect(followup.at(-1)?.text).toBe(draft.pedagogy?.conceptual);
    expect(JSON.stringify(await mock.listSessions())).not.toContain('Demo kettle');
  });

  it('limits teaching tags to the educator and the selected chat', async () => {
    const mock = new MockApiClient();
    const start = (key: string) => mock.startSession('food-culture', null, keyFrom(key), 'learning_v1');
    const session = await start('tagged');
    const other = await start('untagged');
    await expect(mock.teachingAnnotations(session.id)).rejects.toMatchObject({ status: 403 });
    mock.grantAdmin();
    const opening = (await mock.messages(session.id, null)).items[0];
    const tags = await mock.teachingAnnotations(session.id);
    expect(tags[opening.id][0]).toMatchObject({ role: 'Knowledge Checker', values: ['Recall probe', 1, 3] });
    expect((await mock.teachingAnnotations(other.id))[opening.id]).toBeUndefined();
  });

  it('manages separate learning chats and inventories', async () => {
    const mock = new MockApiClient();
    const first = await mock.startSession('food-culture', null, keyFrom('library1'), 'learning_v1');
    const second = await mock.startSession('food-culture', null, keyFrom('library2'), 'learning_v1');
    await mock.sendMessage(first.id, 'I notice the shape', null, keyFrom('only-first'), { action: 'probe_answer' });
    expect((await mock.messages(second.id, null)).items).toHaveLength(1);
    expect((await mock.messages(first.id, null)).items.some(m => m.text === 'I notice the shape')).toBe(true);
    await mock.renameSession(first.id, 'First hypothesis');
    expect((await mock.listSessions()).map(s => s.id)).toEqual([second.id, first.id]);
    expect((await mock.session(first.id)).title).toBe('First hypothesis');
    await mock.deleteSession(first.id);
    await expect(mock.messages(first.id, null)).rejects.toMatchObject({ status: 404 });
    expect((await mock.inventory(null, second.id)).items).toHaveLength(0);
    expect((await mock.listSessions()).map(s => s.id)).toEqual([second.id]);
  });

  it('answers SESSION_ACTIVE with the open session id', async () => {
    const mock = new MockApiClient();
    const session = await mock.startSession('food-culture', null, keyFrom('a'));
    await expect(mock.startSession('street-life', null, keyFrom('b'))).rejects.toMatchObject({ code: 'SESSION_ACTIVE', sessionId: session.id });
  });

  it('removes a discarded item from the inventory', async () => {
    const mock = new MockApiClient();
    const before = (await mock.inventory(null)).items;
    await mock.discardItem(before[0].id);
    const after = (await mock.inventory(null)).items;
    expect(after.map((i) => i.id)).not.toContain(before[0].id);
    await expect(mock.item(before[0].id)).rejects.toBeInstanceOf(Problem);
  });

  it('fuses two distinct items once per round, and a correct guess reveals the artifact', async () => {
    const mock = new MockApiClient();
    const items = (await mock.inventory(null)).items;
    let session = await mock.startSession('food-culture', 'hard', keyFrom('s'));
    await expect(mock.fuse(session.id, items[0].id, items[0].id, session.version, keyFrom('f0'))).rejects.toMatchObject({ code: 'SAME_ITEM' });
    const fused = await mock.fuse(session.id, items[0].id, items[1].id, session.version, keyFrom('f1'));
    expect(fused.item?.parents).toEqual([items[0].id, items[1].id]);
    session = fused.session;
    const wrong = await mock.guess(session.id, 'a teapot', null, session.version, keyFrom('g1'));
    expect(wrong.correct).toBe(false);
    const right = await mock.guess(session.id, 'bamboo steamer', 'it stacks', session.version, keyFrom('g2'));
    expect(right.correct).toBe(true);
    expect(right.reveal?.artifact.name).toBeTruthy();
    expect(right.session.status).toBe('won');
  });
});

describe('outbox and journal', () => {
  it('keeps queued photos and identical clue text separate across sessions', async () => {
    const file = new MemoryStateFile();
    const outbox = await Outbox.open(file);
    const clue = { level: 1, dimension: 'visual', text: 'Look at the shape.' };
    for (const id of ['first', 'second']) {
      await outbox.enqueue({ id, sessionId: id, version: 1, jpegUri: photo.uri, sha256: photo.sha256,
        width: photo.width, height: photo.height, checks: photo.checks, createdAt: new Date().toISOString() });
      await outbox.record(clue, null, null, id);
    }
    expect(outbox.pending('second')?.id).toBe('second');
    expect(outbox.clues('second')).toHaveLength(1);
    await outbox.forgetSession('first');
    const restored = await Outbox.open(file);
    expect(restored.pending('first')).toBeNull();
    expect(restored.clues('first')).toHaveLength(0);
    expect(restored.pending('second')?.id).toBe('second');
    expect(restored.clues('second')).toHaveLength(1);
  });

  it('survive a relaunch', async () => {
    const file = new MemoryStateFile();
    const first = await Outbox.open(file);
    await first.enqueue({
      id: 'key-1',
      sessionId: 's',
      version: 3,
      jpegUri: photo.uri,
      sha256: photo.sha256,
      width: 640,
      height: 480,
      checks: photo.checks,
      createdAt: new Date().toISOString(),
    });
    const clue = { level: 2, dimension: 'visual', text: 'Steam rises between layers.' };
    await first.record(clue, null, null);
    await first.record(clue, 'item-1', 'Basket');
    await first.updateNote(first.clues()[0].id, 'looks like dim sum');

    const relaunched = await Outbox.open(file);
    expect(relaunched.pending()?.id).toBe('key-1');
    expect(relaunched.clues()).toHaveLength(1);
    expect(relaunched.clues()[0]).toMatchObject({ itemId: 'item-1', itemTitle: 'Basket', note: 'looks like dim sum' });
    await relaunched.record({ ...clue, level: 1 }, 'item-2', 'Second basket');
    expect(relaunched.clues()).toHaveLength(2);
    expect(relaunched.clues().find(entry => entry.itemId === 'item-1')?.note).toBe('looks like dim sum');
    await relaunched.remove('key-1');
    expect((await Outbox.open(file)).pending()).toBeNull();
  });
});

describe('live client', () => {
  function response(status: number, body: unknown, headers: Record<string, string> = {}) {
    return new Response(body === null ? null : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json', ...headers },
    });
  }

  it('retries with the same idempotency key and If-Match', async () => {
    const seen: { key: string | null; match: string | null; auth: string | null }[] = [];
    const replies = [
      new Response('<html>Gateway Timeout</html>', { status: 504 }),
      ...Array.from({ length: 4 }, () =>
        response(409, { type: 't', title: 'busy', status: 409, code: 'IDEMPOTENCY_IN_PROGRESS', retryable: true }),
      ),
      response(409, { type: 't', title: 'busy', status: 409, code: 'IDEMPOTENCY_IN_PROGRESS', retryable: true }),
      response(
        200,
        {
          turn_id: 't-1',
          session: { id: 's', status: 'active', round_no: 2, max_rounds: 5, clue_level: 2, version: 8 },
          messages: [],
          timings_ms: { total: 42 },
        },
        { 'X-Request-ID': 'req-9' },
      ),
    ];
    const fetchImpl = jest.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>;
      seen.push({ key: headers['Idempotency-Key'] ?? null, match: headers['If-Match'] ?? null, auth: headers.Authorization ?? null });
      return replies.shift()!;
    });
    const client = new LiveApiClient({
      baseURL: 'http://mac:8000',
      session: new MemorySession('tok'),
      retryPolicy: immediateRetry,
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });
    const result = await client.fuse('s', 'a', 'b', 7, keyFrom('same-key'));
    expect(result.session.version).toBe(8);
    expect(seen).toHaveLength(7);
    expect(new Set(seen.map((s) => s.key))).toEqual(new Set(['same-key']));
    expect(seen.every((s) => s.match === '"7"' && s.auth === 'Bearer tok')).toBe(true);
    expect(client.log.recent()[0]).toMatchObject({
      status: 200,
      requestId: 'req-9',
      endpoint: 'POST /v1/sessions/s/turns/fusion',
      serverTimingsTotalMs: 42,
    });
  });

  it('bounds pending polls and offers a same-key retry instead of staying busy forever', async () => {
    const fetchImpl = jest.fn(async () => response(409, {
      type: 't', title: 'busy', status: 409, code: 'IDEMPOTENCY_IN_PROGRESS', retryable: true,
    }));
    const client = new LiveApiClient({
      baseURL: 'http://mac:8000',
      session: new MemorySession('tok'),
      retryPolicy: { ...immediateRetry, maxRetries: 0 },
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });
    await expect(client.sendMessage('s', 'Review this clue', null, keyFrom('pending')))
      .rejects.toMatchObject({ code: 'IDEMPOTENCY_IN_PROGRESS' });
    expect(fetchImpl).toHaveBeenCalledTimes(61);
  });

  it('fails a health probe once when the server is missing', async () => {
    const fetchImpl = jest.fn(async () => {
      throw new TypeError('Network request failed');
    });
    const client = new LiveApiClient({
      baseURL: 'http://nowhere:8000',
      session: new MemorySession(),
      retryPolicy: immediateRetry,
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });
    await expect(client.health()).rejects.toBeInstanceOf(TransportError);
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it('signals sign-in on 401 and keeps the server reason', async () => {
    const session = new MemorySession('old');
    const onUnauthorized = jest.fn();
    const client = new LiveApiClient({
      baseURL: 'http://mac:8000',
      session,
      retryPolicy: immediateRetry,
      onUnauthorized,
      fetchImpl: (async () =>
        response(401, { type: 't', title: 'This account is not a MobiClues learner', status: 401, code: 'UNAUTHORIZED', retryable: false })) as unknown as typeof fetch,
    });
    await expect(client.currentUser()).rejects.toMatchObject({ code: 'UNAUTHORIZED', title: 'This account is not a MobiClues learner' });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it('treats a missing active session as none', async () => {
    const client = new LiveApiClient({
      baseURL: 'http://mac:8000',
      session: new MemorySession('t'),
      retryPolicy: immediateRetry,
      fetchImpl: (async () => response(404, { type: 't', title: 'none', status: 404, code: 'VALIDATION_ERROR', retryable: false })) as unknown as typeof fetch,
    });
    await expect(client.activeSession()).resolves.toBeNull();
  });

  it('loads published tracks and searches educator images through FastAPI', async () => {
    const hit = { artifact_id: 'target', name: 'Published object', image_url: '/v1/artifacts/revision/image' };
    const fetchImpl = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
      if (String(url).endsWith('/v1/learning/tracks')) return response(200, ['history']);
      if (String(url).endsWith('/v1/admin/learning-tracks')) {
        return response(200, [{ track: 'history', fixed_artifact_id: null, targets: [{ artifact_id: 'target', name: 'Published object' }] }]);
      }
      if (String(url).endsWith('/v1/admin/learning-tracks/history/assignment')) {
        expect(init?.method).toBe('PUT');
        expect(JSON.parse(String(init?.body))).toEqual({ fixed_artifact_id: 'target' });
        return response(204, null);
      }
      expect(String(url)).toBe('https://server.example/v1/admin/corpus/images/search');
      expect(JSON.parse(String(init?.body))).toEqual({ track: 'history', query: 'ivory figures' });
      expect((init?.headers as Record<string, string>).Authorization).toBe('Bearer tok');
      return response(200, [hit]);
    });
    const client = new LiveApiClient({ baseURL: 'https://server.example', session: new MemorySession('tok'), fetchImpl });
    expect(await client.learningTracks()).toEqual(['history']);
    expect((await client.trackSettings())[0].targets[0].name).toBe('Published object');
    await client.setTrackAssignment('history', 'target');
    expect(await client.searchCorpusImages('history', 'ivory figures')).toEqual([hit]);
  });
});
