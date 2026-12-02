import { openPlaybackSocket, pause, play, seek, stop } from "./api.js?v=20260724-2";

export function createPlayback({ getBpm, onFrame, onConnectionChange, transport = { openPlaybackSocket, play, pause, stop, seek } }) {
  let socket;
  let reconnectTimer;
  let connectionId = 0;
  const connect = () => {
    window.clearTimeout(reconnectTimer);
    const activeConnection = ++connectionId;
    socket?.close();
    socket = transport.openPlaybackSocket({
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
    async play(speed, loop, selection) { await transport.play(speed, loop, selection); connect(); },
    pause: transport.pause,
    stop: transport.stop,
    seek: transport.seek,
    reconnect: connect,
    close() {
      window.clearTimeout(reconnectTimer);
      connectionId += 1;
      socket?.close();
    },
  };
}
