/**
 * Shared browser WebRTC P2P engine for Cedalion consultation rooms.
 * Uses the room's already-open `/api/v1/ai/ws/consultation/{id}` socket
 * plus `/api/v1/ai/webrtc/ice-config` so STUN + env TURN are fetched centrally.
 */
(function (global) {
  "use strict";

  class CedalionWebRtcPeer {
    constructor(opts) {
      this.role = opts.role === "doctor" ? "doctor" : "patient";
      this.getWs = opts.getWs;
      this.localVideoEl = opts.localVideoEl;
      this.remoteVideoEl = opts.remoteVideoEl;
      this.onState = opts.onState || function () {};
      this.pc = null;
      this.localStream = null;
      this.remoteStream = null;
      this.pendingIce = [];
      this.hasRemoteDesc = false;
      this.micEnabled = true;
      this.cameraEnabled = true;
      this.facingMode = "user";
      this.iceServers = [{ urls: ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"] }];
      this.phase = "idle";
    }

    _emit(statusLabel, extra) {
      this.onState({
        phase: this.phase,
        statusLabel: statusLabel,
        micEnabled: this.micEnabled,
        cameraEnabled: this.cameraEnabled,
        ...(extra || {}),
      });
    }

    _sendSignal(type, data) {
      const ws = this.getWs();
      if (!ws || ws.readyState !== WebSocket.OPEN) return false;
      ws.send(JSON.stringify({ type, ...(data || {}) }));
      return true;
    }

    async fetchIceConfig() {
      try {
        const resp = await fetch("/api/v1/ai/webrtc/ice-config");
        if (resp.ok) {
          const data = await resp.json();
          if (Array.isArray(data.ice_servers) && data.ice_servers.length > 0) {
            this.iceServers = data.ice_servers;
          }
        }
      } catch (_) {}
    }

    async startCall() {
      if (this.phase === "connecting" || this.phase === "connected") return;
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        this.phase = "error";
        this._emit("MediaDevices WebRTC camera/mic unavailable.");
        return;
      }
      this.phase = "connecting";
      this._emit("Requesting camera & mic...");
      try {
        await this.fetchIceConfig();
        this.localStream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
          video: { facingMode: this.facingMode, width: { ideal: 640 }, height: { ideal: 480 } },
        });
        if (this.localVideoEl) {
          this.localVideoEl.srcObject = this.localStream;
        }
        this._createPeerConnection();
        for (const track of this.localStream.getTracks()) {
          this.pc.addTrack(track, this.localStream);
        }
        this._sendSignal("webrtc_ready", { peer_role: this.role });
        this._sendSignal("media_state", {
          mic_enabled: this.micEnabled,
          camera_enabled: this.cameraEnabled,
        });
        if (this.role === "doctor") {
          await this._createAndSendOffer();
        } else {
          this._emit("Awaiting doctor WebRTC offer...");
        }
      } catch (err) {
        this.phase = "error";
        this._emit(`WebRTC error: ${err.message || err}`);
      }
    }

    _createPeerConnection() {
      if (this.pc) {
        try { this.pc.close(); } catch (_) {}
      }
      this.pendingIce = [];
      this.hasRemoteDesc = false;
      this.remoteStream = new MediaStream();
      if (this.remoteVideoEl) {
        this.remoteVideoEl.srcObject = this.remoteStream;
      }
      const pc = new RTCPeerConnection({ iceServers: this.iceServers });
      this.pc = pc;

      pc.onicecandidate = (e) => {
        if (e.candidate) {
          this._sendSignal("webrtc_ice", {
            candidate: {
              candidate: e.candidate.candidate,
              sdpMid: e.candidate.sdpMid,
              sdpMLineIndex: e.candidate.sdpMLineIndex,
            },
          });
        }
      };

      pc.ontrack = (e) => {
        if (e.streams && e.streams[0]) {
          e.streams[0].getTracks().forEach((t) => this.remoteStream.addTrack(t));
        } else if (e.track) {
          this.remoteStream.addTrack(e.track);
        }
        if (this.remoteVideoEl) {
          this.remoteVideoEl.srcObject = this.remoteStream;
        }
      };

      pc.onconnectionstatechange = () => {
        const st = pc.connectionState;
        if (st === "connected") {
          this.phase = "connected";
          this._emit("Live Video Connected");
        } else if (st === "disconnected" || st === "failed") {
          this.phase = "reconnecting";
          this._emit("Reconnecting video/audio...");
        } else if (st === "closed") {
          this.phase = "ended";
          this._emit("Call ended");
        }
      };
    }

    async _createAndSendOffer() {
      if (!this.pc) return;
      try {
        const offer = await this.pc.createOffer({ offerToReceiveAudio: true, offerToReceiveVideo: true });
        await this.pc.setLocalDescription(offer);
        this._sendSignal("webrtc_offer", { sdp: offer.sdp, sdp_type: offer.type });
        this._emit("Sent WebRTC offer...");
      } catch (err) {
        this.phase = "error";
        this._emit(`Offer failed: ${err.message || err}`);
      }
    }

    async handleSignal(evt) {
      if (!evt || !evt.type) return;
      if (evt.type === "webrtc_ready") {
        if (this.role === "doctor" && this.pc) {
          await this._createAndSendOffer();
        }
      } else if (evt.type === "webrtc_offer") {
        if (!this.localStream) {
          await this.startCall();
        }
        if (!this.pc || !evt.sdp) return;
        await this.pc.setRemoteDescription(new RTCSessionDescription({ type: evt.sdp_type || "offer", sdp: evt.sdp }));
        this.hasRemoteDesc = true;
        await this._flushPendingIce();
        const answer = await this.pc.createAnswer();
        await this.pc.setLocalDescription(answer);
        this._sendSignal("webrtc_answer", { sdp: answer.sdp, sdp_type: answer.type });
        this._emit("Answer sent; establishing media...");
      } else if (evt.type === "webrtc_answer") {
        if (!this.pc || !evt.sdp) return;
        await this.pc.setRemoteDescription(new RTCSessionDescription({ type: evt.sdp_type || "answer", sdp: evt.sdp }));
        this.hasRemoteDesc = true;
        await this._flushPendingIce();
      } else if (evt.type === "webrtc_ice") {
        if (!evt.candidate) return;
        const cand = new RTCIceCandidate(evt.candidate);
        if (this.pc && this.hasRemoteDesc) {
          try { await this.pc.addIceCandidate(cand); } catch (_) {}
        } else {
          this.pendingIce.push(cand);
        }
      } else if (evt.type === "media_state") {
        this._emit(this.phase === "connected" ? "Live Video Connected" : this.phase, {
          remoteMicEnabled: evt.mic_enabled,
          remoteCameraEnabled: evt.camera_enabled,
        });
      } else if (evt.type === "webrtc_hangup") {
        this.endCall(false);
        this._emit("Remote participant ended call");
      }
    }

    async _flushPendingIce() {
      while (this.pendingIce.length > 0 && this.pc) {
        const c = this.pendingIce.shift();
        try { await this.pc.addIceCandidate(c); } catch (_) {}
      }
    }

    toggleMic() {
      this.micEnabled = !this.micEnabled;
      if (this.localStream) {
        this.localStream.getAudioTracks().forEach((t) => { t.enabled = this.micEnabled; });
      }
      this._sendSignal("media_state", { mic_enabled: this.micEnabled, camera_enabled: this.cameraEnabled });
      this._emit(this.phase === "connected" ? "Live Video Connected" : "Call active");
    }

    toggleCamera() {
      this.cameraEnabled = !this.cameraEnabled;
      if (this.localStream) {
        this.localStream.getVideoTracks().forEach((t) => { t.enabled = this.cameraEnabled; });
      }
      this._sendSignal("media_state", { mic_enabled: this.micEnabled, camera_enabled: this.cameraEnabled });
      this._emit(this.phase === "connected" ? "Live Video Connected" : "Call active");
    }

    endCall(notifyPeer = true) {
      if (notifyPeer) {
        this._sendSignal("webrtc_hangup", { ended_by: this.role });
      }
      if (this.localStream) {
        this.localStream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
        this.localStream = null;
      }
      if (this.pc) {
        try { this.pc.close(); } catch (_) {}
        this.pc = null;
      }
      if (this.localVideoEl) this.localVideoEl.srcObject = null;
      if (this.remoteVideoEl) this.remoteVideoEl.srcObject = null;
      this.pendingIce = [];
      this.hasRemoteDesc = false;
      this.phase = "ended";
      this._emit("Call ended");
    }
  }

  global.CedalionWebRtcPeer = CedalionWebRtcPeer;
})(window);
