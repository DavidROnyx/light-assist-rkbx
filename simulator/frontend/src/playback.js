import { openPlaybackSocket, pause, play, seek, stop } from "./api.js?v=20260724-2";

export function createPlayback({ getBpm, onFrame, onConnectionChange }) {
  let socket;
  let reconnectTimer;
  let connectionId = 0;
  const connect = () => {
    window.clearTimeout(reconnectTimer);
    const activeConnection = ++connectionId;
    socket?.close();
    socket = openPlaybackSocket({
      bpm: getBpm(),
      fps: 30,
      onFrame: (frame) => {
        if (activeConnection === connectionId) onFrame(frame);
      },
      onClose: () => {
        if (activeConnection === connectionId) onConnectionChange(false);
      },
    });
    socket.onopen = () => {
      if (activeConnection === connectionId) onConnectionChange(true);
    };
  };
  return {
    connect,
    updateBpm() {
      window.clearTimeout(reconnectTimer);
      reconnectTimer = window.setTimeout(connect, 120);
    },
    async play(speed, loop) { await play(speed, loop); connect(); },
    pause,
    stop,
    seek,
    reconnect: connect,
    close() {
      window.clearTimeout(reconnectTimer);
      connectionId += 1;
      socket?.close();
    },
  };
}
