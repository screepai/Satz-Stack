// API client. Relative paths only. Never assumes answers.
// When the URL has ?mock=1 every call is routed to mock-api.js instead.
import { lang } from './i18n.js';
import { getDeviceId } from './identity-store.js';
import { loadMetGrammar, recordSeenPuzzle } from './storage.js';

export const isMock = new URLSearchParams(location.search).get('mock') === '1';

let mockMod = null;
async function mock() {
  mockMod = mockMod || (await import('./mock-api.js'));
  return mockMod;
}

// Every request has a deadline so a slow server never leaves a loading state on screen forever.
// Tutor-backed calls get longer: the server itself gives the tutor up to 20 s before falling back.
const TIMEOUT_MS = 15000;
const TUTOR_TIMEOUT_MS = 30000; // embedding lookup(s), then the tutor's 20-second deadline

export async function request(method, url, body, { timeout = TIMEOUT_MS, headers = null, raw = false, response = false, signal } = {}) {
  const ctrl = new AbortController();
  const abort = () => ctrl.abort();
  if (signal?.aborted) ctrl.abort();
  else signal?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(() => ctrl.abort(), timeout);
  let res;
  try {
    res = await fetch(url, {
      method,
      // X-Lang tells the server which language to answer in (puzzle text, hints, errors, Misaki lines): 'vi' or 'en'.
      // X-Device-Id lets per-client limits count each device, so a class behind one school IP doesn't share them.
      headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), 'X-Lang': lang(), 'X-Device-Id': getDeviceId(), ...(headers || {}) },
      body: body ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
    });
  } catch (e) {
    throw new Error(e.name === 'AbortError' ? 'Máy chủ phản hồi quá lâu. Thử lại sau.' : 'Không kết nối được máy chủ.');
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', abort);
  }
  if (!res.ok) {
    let detail = '';
    let body = null;
    try {
      body = await res.json();
      detail = body.detail;
    } catch {
      /* ignore */
    }
    const err = new Error(typeof detail === 'string' && detail ? detail : 'Lỗi máy chủ (' + res.status + ')');
    err.status = res.status;
    err.body = body; // a 409 on a sync PUT carries the server copy here
    throw err;
  }
  if (raw || res.status === 204) return null;
  if (response) return res;
  return res.json();
}

// The learner's listening opt-out lasts until reload. Replacement filters belong to the activity that served the puzzle.
let listenOff = false;

/** Bind puzzle requests to the activity that owns them. Unscoped requests always stay in solo practice. */
/** A scored serve (ranked, race, tournament, PvP) names its puzzle by a run-scoped alias until it is answered (docs/tournament.md 16.1). */
export const isPuzzleAlias = (id) => typeof id === 'string' && id.startsWith('r_');

export function createPuzzleSession({ run, match, room, extra, onRoundOver } = {}) {
  const runFields = run?.id && run.token ? { run_id: run.id, run_token: run.token } : {};
  const matchFields = match?.id && match.token ? { match_id: match.id, match_token: match.token } : {};
  const roomFields = room?.code && room.player_token ? { room: room.code, player_token: room.player_token } : {};
  const credentials = { ...runFields, ...matchFields, ...roomFields };
  const inCompetition = Object.keys(credentials).length > 0;
  // a tournament round is over: the server answers 410 with { code: 'round_over' }; the game ends the attempt
  const roundOver = (e) => {
    if (e?.status === 410 && e.body?.code === 'round_over') onRoundOver?.();
    throw e;
  };
  let listeningPuzzle;
  const puzzlePath = (id, operation) => '/api/puzzle/' + encodeURIComponent(id) + '/' + operation;

  return {
    inCompetition,

    async nextPuzzle(params, { signal } = {}) {
      if (inCompetition) {
        const { listen, ...filters } = params;
        params = { ...filters, ...credentials };
      } else {
        const met = loadMetGrammar();
        if (met.length) params = { ...params, met_grammar: met };
        if (listenOff) params = { ...params, listen_disabled: true };
      }
      const puzzle = isMock ? await (await mock()).nextPuzzle(params)
        : await request('POST', '/api/puzzle/next', params, { signal }).catch(roundOver);
      // A listening panel can replace its puzzle with another that uses the same filters.
      if (!inCompetition && puzzle?.type === 'listen') {
        listeningPuzzle = { id: puzzle.id, params };
      }
      return puzzle;
    },

    async cantListen(id) {
      if (!inCompetition) listenOff = true;
      const filters = listeningPuzzle?.id === id ? listeningPuzzle.params : {};
      const body = { kind: 'rescue', ...filters, listen_disabled: true, ...credentials };
      const res = isMock ? await (await mock()).cantListen(id, body)
        : await request('POST', puzzlePath(id, 'cant-listen'), body);
      if (res?.puzzle?.id) recordSeenPuzzle(res.puzzle.id);
      return res;
    },

    async submitAnswer(id, answer) {
      const body = { ...answer, ...credentials, ...(extra?.() || {}) }; // extra: tournament runs add the left-game count
      if (isMock) return (await mock()).submitAnswer(id, body);
      return request('POST', puzzlePath(id, 'answer'), body).catch(roundOver);
    },

    async getHint(id, level, { coach = false } = {}) {
      if (isMock) return (await mock()).getHint(id, level, matchFields.match_id ? matchFields : null);
      const query = new URLSearchParams({ level, ...credentials });
      if (coach) query.set('coach', 'true');
      return request('GET', puzzlePath(id, 'hint') + '?' + query, null, coach ? { timeout: TUTOR_TIMEOUT_MS } : undefined);
    },

    async explainChoice(id, answer, { coach = false, level = 'standard' } = {}) {
      const body = { ...answer, ...credentials };
      if (isMock) {
        if (coach) return (await mock()).coachChoice(id, body, level);
        const result = await (await mock()).submitAnswer(id, { ...body, reveal: true });
        return { text: result.explanation || result.message, source: 'canned' };
      }
      const query = coach ? '?' + new URLSearchParams({ coach: 'true', level }) : '';
      return request('POST', puzzlePath(id, 'explain') + query, body, { timeout: TUTOR_TIMEOUT_MS });
    },
  };
}

export const plainPuzzles = createPuzzleSession();
export const { nextPuzzle, submitAnswer } = plainPuzzles;

export async function rematch(id, level) {
  if (isMock) return (await mock()).rematch(id, level);
  return request('GET', '/api/puzzle/' + encodeURIComponent(id) + '/rematch?level=' + encodeURIComponent(level), null, { timeout: TUTOR_TIMEOUT_MS });
}

/** -> [{ key, topic, vi, en, count }] the grammar points the puzzle bank covers (count 0 = no puzzles yet). */
export async function grammarPoints() {
  if (isMock) return (await mock()).grammarPoints();
  return request('GET', '/api/grammar-points');
}

/** The server voice for one grammar-card example -> { speech_audio: '/api/listen/<token>.wav' }. alt 1 = the example's `alt` sentence. 404 unknown, 503 no voice. */
export async function grammarExampleAudio(key, index, alt = 0) {
  if (isMock) return (await mock()).grammarExampleAudio(key, index, alt);
  return request('GET', '/api/grammar/' + encodeURIComponent(key) + '/audio/' + Number(index) + '?alt=' + (alt ? 1 : 0), null, { timeout: 12000 });
}

/** -> [{ key, title{vi,en}, rule{vi,en}, pattern, examples[{ de, alt?, vi, en }], mistake{ wrong, right, note{vi,en} }, compare_vi?{vi,en}, related[keys] }]. All cards, both languages. */
export async function grammarCards() {
  if (isMock) return (await mock()).grammarCards();
  return request('GET', '/api/grammar');
}

// ---- Satz Rows ----
export async function rowsLevels() {
  if (isMock) return (await mock()).rowsLevels();
  return request('GET', '/api/rows/levels');
}

export async function rowsLevel(id) {
  if (isMock) return (await mock()).rowsLevel(id);
  return request('GET', '/api/rows/levels/' + encodeURIComponent(id));
}

export async function rowsRun(id, body) {
  if (isMock) return (await mock()).rowsRun(id, body);
  return request('POST', '/api/rows/levels/' + encodeURIComponent(id) + '/run', body);
}

export async function rowsPractice(id) {
  if (isMock) return (await mock()).rowsPractice(id);
  return request('GET', '/api/rows/levels/' + encodeURIComponent(id) + '/practice');
}

/** End-of-run tutor summary. body: { level, mode, end_reason, wrong: [...] } */
export async function debrief(body) {
  if (isMock) return (await mock()).debrief(body);
  return request('POST', '/api/rescue/debrief', body, { timeout: TUTOR_TIMEOUT_MS });
}

// ---- Verified Satz Rows runs (docs/syntax-rows.md#8-verified-satz-rows-runs): no mock, no UI entry point yet ----
/** { device_id, scenes: ['d1', ...] } -> { run_id, run_token, index, count, scene } */
export async function rowsRunCreate(body) {
  if (isMock) throw new Error('Verified Satz Rows runs need the server.');
  return request('POST', '/api/rows/runs', body);
}

/** -> { index, count, scene }: the next served scene (only after the current one passed). */
export async function rowsRunNext(runId, runToken) {
  return request('POST', '/api/rows/runs/' + encodeURIComponent(runId) + '/next', { run_token: runToken });
}

/** { run_token, moves, client_score } -> { status: 'verified', score, stars, passed, scenes, duration_s } | { status: 'rejected', reason } */
export async function rowsRunFinish(runId, body) {
  return request('POST', '/api/rows/runs/' + encodeURIComponent(runId) + '/finish', body);
}

export async function rowsHint(id, level, errorGroup, attempt) {
  if (isMock) return (await mock()).rowsHint(id, level, errorGroup);
  const path = '/api/rows/levels/' + encodeURIComponent(id) + '/hint?level=' + level;
  if (attempt) return request('POST', path, attempt, { timeout: TUTOR_TIMEOUT_MS });
  return request('GET', path + (errorGroup ? '&error_group=' + encodeURIComponent(errorGroup) : ''));
}

// ---- Article drill (der/die/das): practice only, nothing is posted ----
/** level: easy|standard -> { nouns: [{ lemma, gender: 'm'|'f'|'n', plural: string|null, vi, en }] } */
export async function articleDrill(level, n = 20) {
  if (isMock) return (await mock()).articleDrill(level, n);
  return request('GET', '/api/drill/articles?level=' + encodeURIComponent(level) + '&n=' + n, null, { timeout: 8000 });
}

// ---- Custom puzzle sets (one pasted German sentence) ----
const CUSTOM_TIMEOUT_MS = 30000;

/** body: { text, level? } -> { id, topic, text, puzzles, skipped }. Errors carry `.status` (422 = learner-facing detail, 429 = rate limited). */
export async function createCustomSet(body) {
  if (isMock) return (await mock()).createCustomSet(body);
  return request('POST', '/api/custom/sets', body, { timeout: CUSTOM_TIMEOUT_MS });
}

/** -> same shape as createCustomSet, with text: null (shared link). */
export async function getCustomSet(id, level) {
  if (isMock) return (await mock()).getCustomSet(id, level);
  return request('GET', '/api/custom/sets/' + encodeURIComponent(id) + (level ? '?level=' + encodeURIComponent(level) : ''));
}

// ---- Chat with Misaki (docs/misaki.md) ----
const MISAKI_PUZZLE_TIMEOUT_MS = 45000; // tutor (up to ~20 s) + the checks that build the set

/** body: { messages: [{role: 'user'|'misaki', text}], context?: { level, weak_topics } } -> { text, source, mood, action }. */
export async function misakiChat(body) {
  if (isMock) return (await mock()).misakiChat(body);
  return request('POST', '/api/misaki/chat', body, { timeout: TUTOR_TIMEOUT_MS });
}

/** Streaming SSE variant emitting tool status and early cards before resolving to the final chat reply. */
export async function misakiChatStream(body, { onStatus = null, onCards = null, signal = null } = {}) {
  if (isMock) return (await mock()).misakiChat(body);
  const res = await request('POST', '/api/misaki/chat/stream', body, { timeout: TUTOR_TIMEOUT_MS, response: true, signal });
  const ct = (res.headers.get('content-type') || '').toLowerCase();
  if (!ct.includes('text/event-stream') || !res.body) return res.json();
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = '';
  let eventName = '';
  let finalReply = null;
  let streamErr = null;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf('\n')) !== -1) {
        const line = buf.slice(0, idx).replace(/\r$/, '');
        buf = buf.slice(idx + 1);
        if (!line) { eventName = ''; continue; }
        if (line.startsWith('event:')) { eventName = line.slice(6).trim(); continue; }
        if (!line.startsWith('data:')) continue;
        const raw = line.slice(5).trim();
        if (!raw) continue;
        const parsed = JSON.parse(raw);
        if (eventName === 'status') onStatus?.(parsed);
        else if (eventName === 'cards') onCards?.(parsed);
        else if (eventName === 'done') finalReply = parsed;
        else if (eventName === 'error') {
          streamErr = Object.assign(new Error(parsed.detail || 'Stream error'), { status: parsed.status || 500 });
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
  if (streamErr) throw streamErr;
  if (!finalReply) throw new Error('Incomplete Misaki chat stream');
  return finalReply;
}

export async function misakiActivities() {
  if (isMock) return (await mock()).misakiActivities();
  return request('GET', '/api/misaki/activities');
}

export async function lexiconCatalog() {
  if (isMock) {
    return {
      version: 1,
      total: 3,
      counts: { noun: 1, verb: 1, preposition: 1 },
      items: [
        { id: 'noun:tisch', kind: 'noun', word: 'Tisch', article: 'der', gender: 'm', plural: 'Tische', genitive: 'Tisches', vi: 'cái bàn', en: 'table', forms: ['Tische', 'Tischen'] },
        { id: 'verb:warten', kind: 'verb', word: 'warten', present: { ich: 'warte', du: 'wartest', 'er/sie/es': 'wartet', wir: 'warten', ihr: 'wartet', 'sie/Sie': 'warten' }, perfekt: 'hat gewartet', frames: ['auf + AKK'], vi: 'chờ đợi', en: 'wait', forms: ['wartet', 'gewartet'] },
        { id: 'preposition:mit', kind: 'preposition', word: 'mit', case: 'dat', vi: 'với, bằng', en: 'with' },
      ],
    };
  }
  return request('GET', '/api/lexicon', null, { timeout: 12000 });
}

export async function lexiconAudio(entryId) {
  if (isMock) throw new Error('Mock mode does not stream audio');
  return request('GET', '/api/lexicon/audio/' + encodeURIComponent(entryId), null, { timeout: 10000 });
}

export async function storiesCatalog() {
  if (isMock) {
    return {
      version: 1,
      total: 1,
      items: [{
        id: 'a1_baeckerei', level: 'A1', kind: 'dialogue', estimated_min: 2,
        title_de: 'Morgens beim Bäcker',
        title: lang() === 'en' ? 'Morning at the Bakery' : 'Buổi sáng ở tiệm bánh',
        summary: lang() === 'en' ? 'Linh buys bread rolls and coffee on the way to German class.' : 'Linh mua bánh mì và cà phê trên đường đi học tiếng Đức.',
        grammar_focus: ['akkusativ', 'genus'], line_count: 2, question_count: 1,
      }],
    };
  }
  return request('GET', '/api/stories', null, { timeout: 10000 });
}

export async function storyDetail(storyId) {
  if (isMock) {
    return {
      id: 'a1_baeckerei', level: 'A1', kind: 'dialogue', estimated_min: 2,
      title_de: 'Morgens beim Bäcker',
      title: lang() === 'en' ? 'Morning at the Bakery' : 'Buổi sáng ở tiệm bánh',
      summary: lang() === 'en' ? 'Linh buys bread rolls and coffee.' : 'Linh mua bánh mì và cà phê.',
      grammar_focus: ['akkusativ', 'genus'],
      lines: [
        { index: 0, speaker: 'Bäcker', de: 'Guten Morgen! Was möchten Sie heute?', translation: lang() === 'en' ? 'Good morning! What would you like today?' : 'Chào buổi sáng! Hôm nay bạn muốn mua gì?' },
        { index: 1, speaker: 'Linh', de: 'Ich nehme einen Kaffee mit Milch, aber ohne Zucker.', translation: lang() === 'en' ? 'I will take a coffee with milk, without sugar.' : 'Cho tôi một ly cà phê sữa không đường.' },
      ],
      vocab_cards: [],
      questions: [{
        id: 'q1', skill: 'listen',
        prompt: lang() === 'en' ? 'How does Linh order her coffee?' : 'Linh gọi cà phê như thế nào?',
        options: [
          { id: 'a', text: lang() === 'en' ? 'Tea with sugar' : 'Trà có đường' },
          { id: 'b', text: lang() === 'en' ? 'Coffee with milk, no sugar' : 'Cà phê sữa không đường' },
          { id: 'c', text: lang() === 'en' ? 'Black coffee' : 'Cà phê đen' },
        ],
      }],
    };
  }
  return request('GET', '/api/stories/' + encodeURIComponent(storyId), null, { timeout: 10000 });
}

export async function checkStory(storyId, answers) {
  if (isMock) {
    const ok = answers?.q1 === 'b';
    return {
      story_id: storyId, score: ok ? 1 : 0, total: 1, passed: ok, grammar_focus: ['akkusativ'],
      results: [{ id: 'q1', ok, picked: answers?.q1 || null, correct: 'b', evidence_line: 1,
        explanation: lang() === 'en' ? 'Linh says: einen Kaffee mit Milch, aber ohne Zucker.' : 'Linh nói: einen Kaffee mit Milch, aber ohne Zucker.' }],
    };
  }
  return request('POST', '/api/stories/' + encodeURIComponent(storyId) + '/check', { answers }, { timeout: 10000 });
}

export async function storyLineAudio(storyId, lineIndex) {
  if (isMock) throw new Error('Mock mode does not stream audio');
  return request('GET', '/api/stories/' + encodeURIComponent(storyId) + '/audio/' + Number(lineIndex), null, { timeout: 10000 });
}

export async function misakiTranscribe(body, signal) {
  if (isMock) return { transcript: 'Ich lerne heute Deutsch.', source: 'ai' };
  return request('POST', '/api/misaki/transcribe', body, { timeout: TUTOR_TIMEOUT_MS, signal });
}

export async function misakiPhoto(body, signal) {
  if (isMock) {
    return {
      summary: 'Mình đã đọc câu trong ảnh: Ich trinke Kaffee.',
      extracted_text: 'Ich trinke Kaffee.',
      sentence_checks: [{ sentence: 'Ich trinke Kaffee.', checked: true, ok: true }],
      word_cards: [],
      action: null,
      source: 'ai',
    };
  }
  return request('POST', '/api/misaki/photo', body, { timeout: TUTOR_TIMEOUT_MS, signal });
}

/** body: { topic, idea, level, from_puzzles?: up to 5 bank puzzle ids the learner got wrong, voice?, voice_language? } -> { set, source: 'ai'|'canned', note, voice? }. `set` has the custom-set shape. 429 = rate limited. */
export async function misakiPuzzle(body) {
  if (isMock) return (await mock()).misakiPuzzle(body);
  return request('POST', '/api/misaki/puzzle', body, { timeout: MISAKI_PUZZLE_TIMEOUT_MS });
}

export async function misakiReviewPuzzle({ source, focus, variants }, level) {
  const body = { ...source, focus, level, exclude_ids: variants ?? [] };
  if (isMock) return (await mock()).misakiReviewPuzzle(body);
  return request('POST', '/api/misaki/review-puzzle', body);
}

export async function misakiVoice(ticket, signal) {
  if (isMock) throw new Error('Mock mode does not stream audio');
  return request('POST', '/api/misaki/voice', { ticket, stream: true }, { timeout: TUTOR_TIMEOUT_MS, response: true, signal });
}

// ---- Live classroom ----
const keyHeader = (key) => ({ 'X-Teacher-Key': key });
const room = (code) => '/api/rooms/' + encodeURIComponent(code);

/** body: { level, title?, names?: 'random'|'free' } or { set_id: 'c-…', title?, names? } (never both) -> { code, teacher_key, join_url, level, title, names, set_id? }.
 *  429 = rate limited; 404 = the custom set is unknown or expired. */
export async function createRoom(body) {
  if (isMock) return (await mock()).createRoom(body);
  return request('POST', '/api/rooms', body);
}

export async function getRoom(code) {
  if (isMock) return (await mock()).getRoom(code);
  return request('GET', room(code));
}

/** Random-names room: `nickname` is omitted and the server assigns one. The browser's device id goes along so a device that already
 *  joined gets its player back (same nickname, fresh token). -> { player_id, player_token, nickname, level, set_id?, rejoined? }. 409 full, 410 closed, 404, 422 filtered name (free mode). */
export async function joinRoom(code, nickname) {
  const device_id = getDeviceId();
  if (isMock) return (await mock()).joinRoom(code, nickname, device_id);
  return request('POST', room(code) + '/join', { ...(nickname ? { nickname } : {}), device_id });
}

/** Teacher hides a player: 204. That player's token stops working. */
export async function kickPlayer(code, playerId, key) {
  if (isMock) return (await mock()).kickPlayer(code, playerId, key);
  return request('POST', room(code) + '/players/' + encodeURIComponent(playerId) + '/kick', null, { headers: keyHeader(key) });
}

/** body: { player_token, score, status: playing|crash|nofit, bugs_fixed } */
export async function roomProgress(code, body) {
  if (isMock) return null;
  return request('POST', room(code) + '/progress', body, { timeout: 8000 });
}

export async function roomSummary(code, key) {
  if (isMock) return (await mock()).roomSummary(code, key);
  return request('GET', room(code) + '/summary', null, { headers: keyHeader(key), timeout: 8000 });
}

export async function roomCopilot(code, key) {
  if (isMock) return (await mock()).roomCopilot(code, key);
  return request('POST', room(code) + '/copilot', {}, { headers: keyHeader(key), timeout: TUTOR_TIMEOUT_MS });
}

export async function roomCopilotFollowup(code, key) {
  if (isMock) return (await mock()).roomCopilotFollowup(code, key);
  return request('POST', room(code) + '/copilot/followup', {}, { headers: keyHeader(key), timeout: TUTOR_TIMEOUT_MS });
}

export async function closeRoom(code, key) {
  if (isMock) return (await mock()).closeRoom(code, key);
  return request('POST', room(code) + '/close', {}, { headers: keyHeader(key) });
}

export async function deleteRoom(code, key) {
  if (isMock) return (await mock()).deleteRoom(code, key);
  return request('DELETE', room(code), null, { headers: keyHeader(key) });
}

/** The class CSV ('students' | 'answers'), sent with the teacher key header (never in the URL) and X-Lang. -> { blob, disposition } (disposition = the Content-Disposition header text) */
export async function roomExport(code, key, which) {
  if (isMock) return (await mock()).roomExport(code, key, which);
  const res = await request('GET', room(code) + '/export/' + which + '.csv', null, { headers: keyHeader(key), response: true, timeout: 30000 });
  return { blob: await res.blob(), disposition: res.headers.get('Content-Disposition') || '' };
}

// ---- Classroom tournament (docs/tournament.md section 10). Times are epoch seconds. ----
/** Teacher: body { rounds: 1-5, round_s: 180|300|420, teams?: 0|2|3|4, team_pick?: 'random'|'teacher' } -> the teacher block
 *  (same object as summary.tournament; `teams` is { count, pick, members: [{ player_id, nickname, team }], standings } or null).
 *  409: one exists already, the room is not in random naming, or it uses a custom puzzle set. */
export async function tournamentCreate(code, key, body) {
  if (isMock) return (await mock()).tournamentCreate(code, key, body);
  return request('POST', room(code) + '/tournament', body, { headers: keyHeader(key) });
}

/** Teacher, lobby only: body { teams: 0|2|3|4, team_pick } changes the teams; everyone starts over without a team -> view. */
export async function tournamentTeams(code, key, body) {
  if (isMock) return (await mock()).tournamentTeams(code, key, body);
  return request('POST', room(code) + '/tournament/teams', body, { headers: keyHeader(key) });
}

/** Teacher, between rounds: body { player_id, team: 1-4 | null } moves a player (null = no team: teacher picks, before round 1) -> view. */
export async function tournamentTeam(code, key, body) {
  if (isMock) return (await mock()).tournamentTeam(code, key, body);
  return request('POST', room(code) + '/tournament/team', body, { headers: keyHeader(key) });
}

/** Teacher: the 1v1 final (docs/tournament.md 16.4). body { action: 'start' | 'cancel' | 'show', player_ids? } -> view.
 *  409 before the last round, while another match is on, or on a tie without a pick; 422 for a pick outside the pool. */
export async function tournamentFinal(code, key, body) {
  if (isMock) return (await mock()).tournamentFinal(code, key, body);
  return request('POST', room(code) + '/tournament/final', body, { headers: keyHeader(key) });
}

/** The projector's read-only view of a final: GET /api/pvp/watch?token=... sends `watch` messages (real server only). */
export function openWatchSocket(token) {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return new WebSocket(`${proto}//${location.host}/api/pvp/watch?token=${encodeURIComponent(token)}`);
}

/** Teacher: starts the next round. body { level? } -> view. 409 unless the state is lobby or results and rounds remain. */
export async function tournamentRound(code, key, body = {}) {
  if (isMock) return (await mock()).tournamentRound(code, key, body);
  return request('POST', room(code) + '/tournament/round', body, { headers: keyHeader(key) });
}

/** Teacher: ends the running round early (ends_at becomes now) -> view. 409 unless the state is round. */
export async function tournamentEndRound(code, key) {
  if (isMock) return (await mock()).tournamentEndRound(code, key);
  return request('POST', room(code) + '/tournament/end-round', {}, { headers: keyHeader(key) });
}

/** Teacher: body { player_id, round_no, undo? } voids (or restores) one player's score for one round -> view. 409 once the tournament is done. */
export async function tournamentVoid(code, key, body) {
  if (isMock) return (await mock()).tournamentVoid(code, key, body);
  return request('POST', room(code) + '/tournament/void', body, { headers: keyHeader(key) });
}

/** Teacher: closes the tournament and shows the podium -> view. 409 unless the state is lobby or results. */
export async function tournamentDone(code, key) {
  if (isMock) return (await mock()).tournamentDone(code, key);
  return request('POST', room(code) + '/tournament/done', {}, { headers: keyHeader(key) });
}

/** Student long-poll: returns at once without `since` or when rev > since, else holds up to 20 s. Resolves null on 204 (poll again).
 *  -> { rev, state: 'lobby'|'round'|'results'|'done', round_no, rounds, level, starts_at, ends_at, server_now,
 *       you: { attempts_used, attempts_left, best_score, round_points, total_points, rank, overall_rank?, awards?, team? },
 *       teams?: [{ team, points, place }] | null }
 *  No tournament: { state: 'none', rev: 0, ... }. 403 bad token, 410 room closed. `awards` (a list of 'bug_hunter' | 'clean_run' | 'most_improved')
 *  is optional: the student's own side awards on the final screen. */
export async function tournamentWatch(code, token, { since, signal } = {}) {
  if (isMock) return (await mock()).tournamentWatch(code, token, { since, signal });
  const q = new URLSearchParams({ player_token: token });
  if (since != null) q.set('since', since);
  return request('GET', room(code) + '/tournament?' + q, null, { signal, timeout: 30000 });
}

/** Student: starts an attempt. -> { attempt_no, attempts_left, run_id, run_token, seed, level, starts_at, ends_at }.
 *  409 outside a round or when the cap is used; 410 after the cut-off (ends_at - 30 s). Puzzle, answer and finish calls of the
 *  run then also carry { room, player_token } and `left`. */
export async function tournamentPlay(code, token) {
  if (isMock) return (await mock()).tournamentPlay(code, token);
  return request('POST', room(code) + '/tournament/play', { player_token: token });
}

/** -> { nickname } a random generated name ("Mèo Xanh 42"). 429 when asked too often. */
export async function fetchNickname() {
  if (isMock) return (await mock()).fetchNickname();
  return request('GET', '/api/nickname');
}

// ---- Progress sync codes (docs/api-contract.md "Progress sync codes"). A 409 on syncPut has the server copy in `err.body`. ----
const syncPath = (code) => '/api/sync/' + encodeURIComponent(code);

/** data = the progress blob -> { code, version, updated_at }. 429 = too many codes from this address. */
export async function syncCreate(data) {
  if (isMock) return (await mock()).syncCreate(data);
  return request('POST', '/api/sync', { data });
}

/** -> { data, version, updated_at }. 404 = unknown, deleted or expired code. */
export async function syncGet(code) {
  if (isMock) return (await mock()).syncGet(code);
  return request('GET', syncPath(code));
}

/** -> { version, updated_at }, or throws status 409 with the current server copy in `err.body` ({ data, version, updated_at }). */
export async function syncPut(code, data, baseVersion) {
  if (isMock) return (await mock()).syncPut(code, data, baseVersion);
  return request('PUT', syncPath(code), { data, base_version: baseVersion });
}

export async function syncDelete(code) {
  if (isMock) return (await mock()).syncDelete(code);
  return request('DELETE', syncPath(code));
}

// ---- Ranked runs, leaderboard, races (docs/ranked-and-race.md) ----
/** body: { kind: 'ranked'|'race', level, nickname, device_id, race? } -> { run_id, run_token, seed, level, kind, race? }. 404/410 race, 422, 429. */
export async function createRun(body) {
  if (isMock) return (await mock()).createRun(body);
  return request('POST', '/api/runs', body);
}

/** body: { run_token, moves, client_score } -> { status: 'verified', score, locks, mistakes, bugs_fixed, best_streak, duration_s, rank, race? } | { status: 'rejected', reason } */
export async function finishRun(id, body) {
  if (isMock) return (await mock()).finishRun(id, body);
  return request('POST', '/api/runs/' + encodeURIComponent(id) + '/finish', body, { timeout: 30000 });
}

/** -> { level, period, entries: [{ rank, nickname, score, locks, at }], you: { rank, score } | null } */
export async function leaderboard({ level, period, device_id }) {
  if (isMock) return (await mock()).leaderboard({ level, period, device_id });
  const q = new URLSearchParams({ level, period });
  if (device_id) q.set('device_id', device_id);
  return request('GET', '/api/leaderboard?' + q.toString());
}

/** body: { level, nickname, device_id } -> { code, seed, level, url } */
export async function createRace(body) {
  if (isMock) return (await mock()).createRace(body);
  return request('POST', '/api/races', body);
}

/** -> { code, level, created_by, created_at, expires_at, results: [{ rank, nickname, score, locks, mistakes, duration_s, finished_at, you? }], playing }
 *  Sends this browser's device id so the server can mark the player's own row (`you: true`). */
export async function getRace(code) {
  if (isMock) return (await mock()).getRace(code);
  let device = '';
  try { device = localStorage.getItem('syntaxstack.device') || ''; } catch { /* storage blocked */ }
  const q = /^[0-9a-f]{32}$/.test(device) ? '?device_id=' + device : '';
  return request('GET', '/api/races/' + encodeURIComponent(code) + q, null, { timeout: 8000 });
}

export const roomQrUrl =(code) => (isMock ? mockQr(code) : room(code) + '/qr.svg');

// Mock only: a decorative placeholder (not a scannable code), as a data URI.
function mockQr(code) {
  let h = 0;
  for (const ch of code) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const n = 25;
  let d = '';
  const finder = (x, y) => `M${x} ${y}h7v7h-7zM${x + 1} ${y + 1}v5h5v-5z`;
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const inFinder = (x < 8 && y < 8) || (x > n - 9 && y < 8) || (x < 8 && y > n - 9);
      if (inFinder) continue;
      h = (Math.imul(h, 1664525) + 1013904223) >>> 0;
      if (h >>> 28 < 7) d += `M${x} ${y}h1v1h-1z`;
    }
  }
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 -2 ${n + 4} ${n + 4}" shape-rendering="crispEdges"><rect x="-2" y="-2" width="${n + 4}" height="${n + 4}" fill="#fff"/><path fill="#111" fill-rule="evenodd" d="${finder(0, 0)}${finder(n - 7, 0)}${finder(0, n - 7)}${d}"/></svg>`;
  return 'data:image/svg+xml;utf8,' + encodeURIComponent(svg);
}

// ---- Real-time 1v1 "Đối kháng" (docs/pvp.md). Tickets come from HTTP, the match itself runs over a WebSocket (pvp.js). ----
const duel = (code) => '/api/pvp/private/' + encodeURIComponent(code);

/** body: { level, nickname, device_id, input_kind?, grammar_skill? } -> { ticket }. Joins quick match. */
export async function pvpPolicy() {
  if (isMock) return (await mock()).pvpPolicy();
  return request('GET', '/api/pvp/policy');
}

export async function pvpQueue(body) {
  if (isMock) return (await mock()).pvpQueue(body);
  return request('POST', '/api/pvp/queue', body);
}

export async function pvpLeaveQueue(ticket) {
  if (isMock) return (await mock()).pvpLeaveQueue(ticket);
  return request('DELETE', '/api/pvp/queue/' + encodeURIComponent(ticket), null, { timeout: 5000 });
}

/** body: { level, nickname, device_id } -> { code, ticket, url }. */
export async function pvpPrivate(body) {
  if (isMock) return (await mock()).pvpPrivate(body);
  return request('POST', '/api/pvp/private', body);
}

/** body: { nickname, device_id } -> { ticket }. 404 unknown, 409 full, 410 expired, 422 filtered name. */
export async function pvpJoinPrivate(code, body) {
  if (isMock) return (await mock()).pvpJoinPrivate(code, body);
  return request('POST', duel(code) + '/join', body);
}

/** body: { level, nickname, device_id, misaki: 1..4, training: bool } -> { ticket }. An immediate match against Misaki. 403: that level is still locked. */
export async function pvpBot(body) {
  if (isMock) return (await mock()).pvpBot(body);
  return request('POST', '/api/pvp/bot', body);
}

/** The Misaki ladder for this device -> { unlocked: n, wins: { "1": k }, games: { "1": k } }. */
export async function pvpMisaki(deviceId) {
  if (isMock) return (await mock()).pvpMisaki(deviceId);
  return request('GET', '/api/pvp/misaki?device_id=' + encodeURIComponent(deviceId), null, { timeout: 8000 });
}

/** A WebSocket-shaped object for GET /api/pvp/ws?ticket=... (the mock returns a same-shaped fake server). */
export async function openPvpSocket(ticket) {
  if (isMock) return new (await mock()).MockPvpSocket(ticket);
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return new WebSocket(`${proto}//${location.host}/api/pvp/ws?ticket=${encodeURIComponent(ticket)}&lang=${lang()}`);
}
