// Stand-ins for the browser audio features that jsdom does not implement.
import { vi } from "vitest";

/**
 * Fake <audio> playback. Clip n is "blob:n"; played lists the clips in the order
 * they started. Fire "ended" on the <audio> element to finish one.
 */
export function fakePlayback() {
  const played = [];
  let clips = 0;
  URL.createObjectURL = vi.fn(() => `blob:${++clips}`);
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(async function () {
    played.push(this.src);
  });
  const pause = vi.spyOn(HTMLMediaElement.prototype, "pause").mockReturnValue();
  return { played, pause };
}

/** Fake microphone; returns the getUserMedia spy and the mic track's stop spy. */
export function fakeMicrophone() {
  const stopTrack = vi.fn();
  const stream = { getTracks: () => [{ stop: stopTrack }] };
  const getUserMedia = vi.fn().mockResolvedValue(stream);
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });

  vi.stubGlobal("MediaRecorder", class {
    state = "inactive";
    mimeType = "audio/webm";
    start() {
      this.state = "recording";
    }
    stop() {
      this.state = "inactive";
      this.ondataavailable?.({ data: new Blob(["speech"]) });
      this.onstop?.();
    }
  });

  vi.stubGlobal("AudioContext", class {
    createMediaStreamSource() {
      return { connect() {} };
    }
    createAnalyser() {
      return { frequencyBinCount: 1, getByteTimeDomainData: (data) => data.fill(128) };
    }
    close() {
      return Promise.resolve();
    }
  });

  return { getUserMedia, stopTrack };
}
