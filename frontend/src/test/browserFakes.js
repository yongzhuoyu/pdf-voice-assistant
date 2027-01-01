// Stand-ins for the browser audio features that jsdom does not implement.
import { vi } from "vitest";

/** Fake <audio> playback; returns the play and pause spies. */
export function fakePlayback() {
  URL.createObjectURL = vi.fn(() => "blob:answer");
  URL.revokeObjectURL = vi.fn();
  return {
    play: vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(),
    pause: vi.spyOn(HTMLMediaElement.prototype, "pause").mockReturnValue(),
  };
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
      this.ondataavailable({ data: new Blob(["speech"]) });
      this.onstop();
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
