// Short recordings are held in memory, transcribed once, then discarded. Nothing sends the transcript as chat.
export const MAX_RECORDING_MS = 15000;
export const MAX_AUDIO_BYTES = 256000;
export const recordingSupported = () => !!(globalThis.navigator?.mediaDevices?.getUserMedia && globalThis.MediaRecorder);

export function createGermanRecorder({ transcribe, onTranscript, onState, onError }) {
  let generation = 0;
  let phase = 'idle';
  let stream = null;
  let recorder = null;
  let timer = null;
  let request = null;
  const state = (next) => { phase = next; onState(next); };
  const release = () => {
    clearTimeout(timer);
    timer = null;
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
  };
  function cancel() {
    generation++;
    request?.abort();
    request = null;
    release();
    if (recorder?.state === 'recording') recorder.stop();
    recorder = null;
    state('idle');
  }
  async function start() {
    if (!recordingSupported()) return onError('unsupported');
    const mine = ++generation;
    state('permission');
    try {
      const acquired = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (mine !== generation) {
        acquired.getTracks().forEach((track) => track.stop());
        return;
      }
      stream = acquired;
      const mimeType = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus']
        .find((mime) => MediaRecorder.isTypeSupported(mime));
      if (!mimeType) throw new Error('unsupported');
      const current = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 32000 });
      recorder = current;
      const chunks = [];
      let size = 0;
      current.ondataavailable = ({ data }) => {
        if (mine !== generation || !data.size) return;
        size += data.size;
        if (size <= MAX_AUDIO_BYTES) chunks.push(data);
        else if (current.state === 'recording') current.stop();
      };
      current.onerror = () => {
        if (mine !== generation) return;
        cancel();
        onError('failed');
      };
      current.onstop = async () => {
        if (mine !== generation) return;
        release();
        recorder = null;
        if (!size || size > MAX_AUDIO_BYTES) {
          state('idle');
          return onError(size ? 'size' : 'empty');
        }
        state('transcribing');
        request = new AbortController();
        try {
          const bytes = new Uint8Array(await new Blob(chunks, { type: mimeType }).arrayBuffer());
          if (mine !== generation) return;
          let binary = '';
          for (let index = 0; index < bytes.length; index += 8000) {
            binary += String.fromCharCode(...bytes.subarray(index, index + 8000));
          }
          const result = await transcribe({ mime: mimeType.split(';')[0], audio: btoa(binary) }, request.signal);
          if (mine !== generation) return;
          if (typeof result?.transcript !== 'string' || !result.transcript.trim()) onError('empty');
          else onTranscript(result.transcript.trim().slice(0, 500));
        } catch {
          if (mine === generation) onError('failed');
        } finally {
          if (mine === generation) { request = null; state('idle'); }
        }
      };
      current.start(1000);
      state('recording');
      timer = setTimeout(() => { if (current.state === 'recording') current.stop(); }, MAX_RECORDING_MS);
    } catch (error) {
      if (mine !== generation) return;
      release();
      state('idle');
      onError(error.name === 'NotAllowedError' ? 'permission' : error.message === 'unsupported' ? 'unsupported' : 'failed');
    }
  }
  return {
    cancel,
    toggle() {
      if (phase === 'recording') { if (recorder?.state === 'recording') recorder.stop(); }
      else if (phase !== 'idle') cancel();
      else void start();
    },
  };
}
