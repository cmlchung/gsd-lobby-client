(function () {
  "use strict";

  const STORAGE_KEY = "gsd_lobby_prefs_v1";

  const state = {
    appVersion: "",
    playVersion: "unknown",
    platform: "web",
    supportedGames: ["gundzaft2", "gundzaft2p", "gundzaft2pf"],
    defaultGame: "gundzaft2",
    damageLevels: [1, 2, 3, 4],
    defaultDamageLevel: 2,
    timerOptions: [120, 150, 180, 210],
    defaultTimer: 180,
    serverConfigured: true,
    connectionState: "disconnected", // disconnected | connecting | connected
    connectedGame: null,
    romHash: null,
    currentRoomId: null,
    selectedRoomId: null,
    rooms: [],
    p2pSelfSlot: null,
    p2pPeerStatus: {},
    relayAvailable: true,
  };

  // DOM elements
  const el = {
    playVersionBadge: document.getElementById("play-version-badge"),
    nameInput: document.getElementById("name-input"),
    ipInput: document.getElementById("ip-input"),
    gameSelect: document.getElementById("game-select"),
    romHashLabel: document.getElementById("rom-hash-label"),
    pickFolderBtn: document.getElementById("pick-folder-btn"),
    configWarning: document.getElementById("config-warning"),
    connectBtn: document.getElementById("connect-btn"),
    roomsTitle: document.getElementById("rooms-title"),
    roomCountBadge: document.getElementById("room-count-badge"),
    roomsList: document.getElementById("rooms-list"),
    roomInput: document.getElementById("room-input"),
    maxPlayersSelect: document.getElementById("max-players-select"),
    damageSelect: document.getElementById("damage-select"),
    timerSelect: document.getElementById("timer-select"),
    relayLabel: document.getElementById("relay-label"),
    relayCheckbox: document.getElementById("relay-checkbox"),
    joinBtn: document.getElementById("join-btn"),
    leaveBtn: document.getElementById("leave-btn"),
    activeRoomEmpty: document.getElementById("active-room-empty"),
    activeRoomContent: document.getElementById("active-room-content"),
    activeRoomHeader: document.getElementById("active-room-header"),
    playersList: document.getElementById("players-list"),
    readyBtn: document.getElementById("ready-btn"),
    statusDot: document.getElementById("status-dot"),
    statusText: document.getElementById("status-text"),
    onlineText: document.getElementById("online-text"),
    modalBackdrop: document.getElementById("modal-backdrop"),
    modalTitle: document.getElementById("modal-title"),
    modalBody: document.getElementById("modal-body"),
    modalOkBtn: document.getElementById("modal-ok-btn"),
  };

  // Platform Bridge Adapter (works identically on pywebview & Android WebView)
  const Host = {
    isAndroid() {
      return typeof window.AndroidLobby !== "undefined" && window.AndroidLobby !== null;
    },
    isPyWebView() {
      return typeof window.pywebview !== "undefined" && window.pywebview && window.pywebview.api;
    },
    async call(method, payload) {
      if (this.isAndroid()) {
        const fn = window.AndroidLobby[method];
        if (typeof fn !== "function") return null;
        const raw = payload === undefined ? fn.call(window.AndroidLobby) : fn.call(window.AndroidLobby, JSON.stringify(payload));
        if (raw === undefined || raw === null || raw === "") return null;
        try {
          return JSON.parse(raw);
        } catch (_e) {
          return raw;
        }
      }
      if (this.isPyWebView()) {
        const fn = window.pywebview.api[method];
        if (typeof fn !== "function") return null;
        return payload === undefined ? await fn() : await fn(payload);
      }
      return null;
    },
  };

  function loadSavedPrefs() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) return JSON.parse(raw);
    } catch (_e) {}
    return {};
  }

  function savePrefs() {
    const prefs = {
      name: el.nameInput.value.trim() || "Player",
      ip: el.ipInput.value.trim(),
      game: el.gameSelect.value,
    };
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    } catch (_e) {}
    Host.call("savePrefs", prefs);
  }

  function setStatus(text, dotState) {
    el.statusText.textContent = text;
    el.statusDot.classList.remove("connected", "connecting");
    if (dotState === "connected") el.statusDot.classList.add("connected");
    else if (dotState === "connecting") el.statusDot.classList.add("connecting");
  }

  function showModal(title, message) {
    el.modalTitle.textContent = title || "Lobby";
    el.modalBody.innerHTML = "";

    const lines = String(message || "").split(/\r?\n/);
    const urlRegex = /(https:\/\/[^\s]+)/g;

    lines.forEach((line, idx) => {
      if (idx > 0) el.modalBody.appendChild(document.createElement("br"));
      const parts = line.split(urlRegex);
      parts.forEach((part) => {
        if (/^https:\/\/[^\s]+$/.test(part)) {
          const a = document.createElement("a");
          a.className = "modal-link";
          a.textContent = part;
          a.href = "#";
          a.addEventListener("click", (ev) => {
            ev.preventDefault();
            Host.call("openUrl", { url: part });
          });
          el.modalBody.appendChild(a);
        } else {
          el.modalBody.appendChild(document.createTextNode(part));
        }
      });
    });

    el.modalBackdrop.classList.remove("hidden");
    el.modalOkBtn.focus();
  }

  function closeModal() {
    el.modalBackdrop.classList.add("hidden");
  }

  function populateSelect(selectEl, values, selectedValue) {
    selectEl.innerHTML = "";
    values.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = String(v);
      opt.textContent = String(v);
      if (String(v) === String(selectedValue)) opt.selected = true;
      selectEl.appendChild(opt);
    });
  }

  function updateRomPreview(info) {
    if (!info) return;
    if (!info.usesHash) {
      state.romHash = null;
      if (info.missingFiles && info.missingFiles.length > 0) {
        el.romHashLabel.textContent = "ROM: missing";
        el.romHashLabel.classList.add("missing");
      } else {
        el.romHashLabel.textContent = "";
        el.romHashLabel.classList.remove("missing");
      }
      return;
    }
    state.romHash = info.romHash || null;
    if (info.romHash) {
      el.romHashLabel.textContent = "ROM: " + info.romHash;
      el.romHashLabel.classList.remove("missing");
    } else {
      el.romHashLabel.textContent = "ROM: missing";
      el.romHashLabel.classList.add("missing");
    }
  }

  async function refreshRomPreview() {
    const gameId = el.gameSelect.value || state.defaultGame;
    const info = await Host.call("getRomHash", { game: gameId });
    if (info) updateRomPreview(info);
  }

  function updateConnectionUI() {
    const isConnected = state.connectionState === "connected";
    const isConnecting = state.connectionState === "connecting";

    el.nameInput.disabled = isConnected || isConnecting;
    el.ipInput.disabled = isConnected || isConnecting;
    el.gameSelect.disabled = isConnected || isConnecting;
    el.connectBtn.disabled = isConnecting || !state.serverConfigured;

    if (isConnected) {
      el.connectBtn.textContent = "Disconnect";
      el.connectBtn.classList.remove("btn-primary");
      el.connectBtn.classList.add("btn-danger");
      el.joinBtn.disabled = false;
      const g = state.connectedGame || el.gameSelect.value || state.defaultGame;
      el.roomsTitle.textContent = "Lobby Rooms (" + g + ")";
    } else if (isConnecting) {
      el.connectBtn.textContent = "Connecting...";
      el.connectBtn.classList.add("btn-primary");
      el.connectBtn.classList.remove("btn-danger");
      el.joinBtn.disabled = true;
      el.leaveBtn.disabled = true;
    } else {
      el.connectBtn.textContent = "Connect";
      el.connectBtn.classList.add("btn-primary");
      el.connectBtn.classList.remove("btn-danger");
      el.joinBtn.disabled = true;
      el.leaveBtn.disabled = true;
      el.roomsTitle.textContent = "Lobby Rooms";
      el.roomCountBadge.classList.add("hidden");
    }

    el.playVersionBadge.textContent = "Play! " + (state.playVersion || "unknown");
  }

  function isVersionMismatch(roomPlayVer) {
    return Boolean(
      roomPlayVer &&
        roomPlayVer !== "unknown" &&
        !String(roomPlayVer).endsWith("+") &&
        state.playVersion &&
        roomPlayVer !== state.playVersion
    );
  }

  function renderRooms(checkLeftRoom) {
    el.roomsList.innerHTML = "";

    if (state.connectionState !== "connected") {
      const empty = document.createElement("div");
      empty.className = "rooms-empty";
      empty.textContent = "Connect to view rooms.";
      el.roomsList.appendChild(empty);
      el.roomCountBadge.classList.add("hidden");
      renderActiveRoom(null);
      return;
    }

    const selectedGame = state.connectedGame || el.gameSelect.value || state.defaultGame;
    const filtered = state.rooms.filter((r) => !r.game || r.game === selectedGame);

    el.roomCountBadge.classList.remove("hidden");
    el.roomCountBadge.textContent = filtered.length === 1 ? "1 room" : filtered.length + " rooms";

    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "rooms-empty";
      empty.textContent = "No rooms yet — create one below.";
      el.roomsList.appendChild(empty);
    }

    let activeRoom = null;
    filtered.forEach((r) => {
      if (r.id === state.currentRoomId) activeRoom = r;

      const maxP = r.maxPlayers || 4;
      const playVer = r.playVersion || "unknown";
      const useRelay = Boolean(r.useRelay);
      const dmg = r.damageLevel != null ? r.damageLevel : state.defaultDamageLevel;
      const tmr = r.timer != null ? r.timer : state.defaultTimer;
      const roomHash = r.romHash || "";
      const hashMismatch = Boolean(roomHash && state.romHash && roomHash !== state.romHash);
      const verMismatch = isVersionMismatch(playVer);

      const item = document.createElement("div");
      item.className = "room-item";
      if (r.id === state.selectedRoomId || r.id === state.currentRoomId) {
        item.classList.add("selected");
      }
      if (hashMismatch || verMismatch) {
        item.classList.add("mismatch");
      }

      const main = document.createElement("div");
      main.className = "room-item-main";
      const nameSpan = document.createElement("span");
      nameSpan.className = "room-name";
      nameSpan.textContent = r.id;
      const countSpan = document.createElement("span");
      countSpan.textContent = "(" + r.count + "/" + maxP + ")";
      main.appendChild(nameSpan);
      main.appendChild(countSpan);

      const tags = document.createElement("div");
      tags.className = "room-tags";

      const modeTag = document.createElement("span");
      modeTag.className = "tag " + (useRelay ? "tag-mode-relay" : "tag-mode-p2p");
      modeTag.textContent = useRelay ? "Relay" : "P2P";
      tags.appendChild(modeTag);

      const rulesTag = document.createElement("span");
      rulesTag.className = "tag";
      rulesTag.textContent = "Dmg " + dmg + " | " + tmr + "s";
      tags.appendChild(rulesTag);

      if (roomHash) {
        const hashTag = document.createElement("span");
        hashTag.className = "tag" + (hashMismatch ? " tag-mismatch" : "");
        hashTag.textContent = hashMismatch ? roomHash + " !" : roomHash;
        tags.appendChild(hashTag);
      }

      const verTag = document.createElement("span");
      verTag.className = "tag" + (verMismatch ? " tag-mismatch" : "");
      verTag.textContent = "Play! " + playVer + (verMismatch ? " !" : "");
      tags.appendChild(verTag);

      item.appendChild(main);
      item.appendChild(tags);

      item.addEventListener("click", () => {
        state.selectedRoomId = r.id;
        el.roomInput.value = r.id;
        el.maxPlayersSelect.value = String(maxP);
        if (state.relayAvailable) {
          el.relayCheckbox.checked = useRelay;
        }
        if (state.damageLevels.includes(dmg)) el.damageSelect.value = String(dmg);
        if (state.timerOptions.includes(tmr)) el.timerSelect.value = String(tmr);
        renderRooms();
      });

      el.roomsList.appendChild(item);
    });

    if (activeRoom) {
      renderActiveRoom(activeRoom);
    } else if (checkLeftRoom && state.currentRoomId !== null) {
      handleLeftRoom();
    } else if (state.currentRoomId === null) {
      renderActiveRoom(null);
    }
  }

  function renderActiveRoom(room) {
    if (!room) {
      el.activeRoomEmpty.classList.remove("hidden");
      el.activeRoomContent.classList.add("hidden");
      el.leaveBtn.disabled = true;
      el.readyBtn.disabled = true;
      el.readyBtn.classList.remove("ready-enabled");
      el.readyBtn.textContent = "WAITING FOR PLAYERS...";
      return;
    }

    el.activeRoomEmpty.classList.add("hidden");
    el.activeRoomContent.classList.remove("hidden");
    el.leaveBtn.disabled = false;

    const maxP = room.maxPlayers || 4;
    const playVer = room.playVersion || "unknown";
    const useRelay = Boolean(room.useRelay);
    const mode = useRelay ? "Relay" : "P2P";
    const dmg = room.damageLevel != null ? room.damageLevel : state.defaultDamageLevel;
    const tmr = room.timer != null ? room.timer : state.defaultTimer;
    const hashPart = room.romHash ? "  [" + room.romHash + "]" : "";

    el.activeRoomHeader.textContent =
      "Room: " + room.id + " (" + room.count + "/" + maxP + ")  [" + mode + "]  [Dmg " + dmg + " | " + tmr + "s]" + hashPart + "  [Play! " + playVer + "]";

    el.playersList.innerHTML = "";
    (room.players || []).forEach((p) => {
      const row = document.createElement("div");
      row.className = "player-row";

      const info = document.createElement("div");
      info.className = "player-info";

      const slotSpan = document.createElement("span");
      slotSpan.className = "player-slot";
      slotSpan.textContent = "P" + p.slot;

      const nameSpan = document.createElement("span");
      nameSpan.className = "player-name";
      nameSpan.textContent = p.name;

      info.appendChild(slotSpan);
      info.appendChild(nameSpan);

      let netText = "";
      let isUnreachable = false;
      if (useRelay) {
        if (typeof p.rttMs === "number" && !Number.isNaN(p.rttMs)) {
          netText = "(" + Math.round(p.rttMs) + "ms)";
        }
      } else {
        if (p.slot === state.p2pSelfSlot) {
          netText = "(You)";
        } else {
          const probe = state.p2pPeerStatus[String(p.slot)] || state.p2pPeerStatus[p.slot];
          if (probe) {
            if (probe.status === "ok" && typeof probe.rttMs === "number") {
              netText = "(" + Math.round(probe.rttMs) + "ms)";
            } else if (probe.status === "unreachable") {
              netText = "(unreachable)";
              isUnreachable = true;
            } else {
              netText = "(probing...)";
            }
          }
        }
      }

      if (netText) {
        const netSpan = document.createElement("span");
        netSpan.className = "player-net" + (isUnreachable ? " unreachable" : "");
        netSpan.textContent = netText;
        info.appendChild(netSpan);
      }

      const st = document.createElement("span");
      st.className = "player-state " + (p.ready ? "ready" : "waiting");
      st.textContent = p.ready ? "READY" : "...";

      row.appendChild(info);
      row.appendChild(st);
      el.playersList.appendChild(row);
    });

    if (room.count === maxP) {
      el.readyBtn.disabled = false;
      el.readyBtn.classList.add("ready-enabled");
      el.readyBtn.textContent = "READY";
    } else {
      el.readyBtn.disabled = true;
      el.readyBtn.classList.remove("ready-enabled");
      el.readyBtn.textContent = "WAITING FOR PLAYERS (" + room.count + "/" + maxP + ")...";
    }
  }

  function handleLeftRoom() {
    state.currentRoomId = null;
    state.p2pSelfSlot = null;
    state.p2pPeerStatus = {};
    renderActiveRoom(null);
    if (state.connectionState === "connected") {
      const g = state.connectedGame || el.gameSelect.value || state.defaultGame;
      setStatus("Connected (" + g + ")", "connected");
    }
  }

  // Events pushed from native host (Python or Android)
  window.__gsdOnEvent = function (eventName, payload) {
    const data = payload || {};
    switch (eventName) {
      case "status":
        if (typeof data.text === "string") {
          setStatus(data.text, state.connectionState === "connected" ? "connected" : state.connectionState === "connecting" ? "connecting" : "disconnected");
        }
        if (typeof data.onlineCount === "number") {
          el.onlineText.textContent = "Online: " + data.onlineCount;
        } else if (data.onlineCount === null) {
          el.onlineText.textContent = "";
        }
        break;

      case "connection":
        state.connectionState = data.state || "disconnected";
        if (data.playVersion) state.playVersion = data.playVersion;
        if (data.game !== undefined) state.connectedGame = data.game;
        if (data.romHash !== undefined) state.romHash = data.romHash;

        if (state.connectionState === "connected") {
          const g = state.connectedGame || el.gameSelect.value || state.defaultGame;
          setStatus("Connected (" + g + ")", "connected");
        } else if (state.connectionState === "connecting") {
          setStatus("Connecting...", "connecting");
        } else {
          state.currentRoomId = null;
          state.rooms = [];
          state.p2pSelfSlot = null;
          state.p2pPeerStatus = {};
          el.onlineText.textContent = "";
          setStatus(data.statusText || "Disconnected", "disconnected");
          refreshRomPreview();
        }
        updateConnectionUI();
        renderRooms();
        break;

      case "server_info":
        state.relayAvailable = Boolean(data.relayAvailable);
        el.relayCheckbox.disabled = !state.relayAvailable;
        el.relayLabel.classList.toggle("disabled", !state.relayAvailable);
        if (!state.relayAvailable) {
          el.relayCheckbox.checked = false;
        }
        if (data.game && state.supportedGames.includes(data.game)) {
          state.connectedGame = data.game;
          el.gameSelect.value = data.game;
          el.roomsTitle.textContent = "Lobby Rooms (" + data.game + ")";
          if (state.currentRoomId === null && state.connectionState === "connected") {
            setStatus("Connected (" + data.game + ")", "connected");
          }
        }
        break;

      case "rooms_update":
        state.rooms = Array.isArray(data.rooms) ? data.rooms : [];
        renderRooms(true);
        break;

      case "joined_room":
        state.currentRoomId = data.roomId || null;
        if (data.useRelay === true) {
          state.p2pSelfSlot = null;
          state.p2pPeerStatus = {};
        } else if (typeof data.selfSlot === "number") {
          state.p2pSelfSlot = data.selfSlot;
        }
        if (state.currentRoomId) {
          el.leaveBtn.disabled = false;
          setStatus("Joined room: " + state.currentRoomId, "connected");
        }
        renderRooms(false);
        break;

      case "left_room":
        handleLeftRoom();
        renderRooms();
        break;

      case "p2p_status":
        if (data.roomId && data.roomId === state.currentRoomId) {
          state.p2pPeerStatus = data.bySlot || {};
          if (typeof data.selfSlot === "number") {
            state.p2pSelfSlot = data.selfSlot;
          }
          const active = state.rooms.find((r) => r.id === state.currentRoomId) || null;
          if (active) renderActiveRoom(active);
        }
        break;

      case "rom_info":
        updateRomPreview(data);
        break;

      case "dialog":
        showModal(data.title || "Lobby", data.message || "");
        break;
    }
  };

  // UI Event Listeners
  el.connectBtn.addEventListener("click", () => {
    savePrefs();
    if (state.connectionState === "connected") {
      Host.call("disconnect");
      return;
    }
    Host.call("connect", {
      name: el.nameInput.value.trim() || "Player",
      ip: el.ipInput.value.trim(),
      game: el.gameSelect.value || state.defaultGame,
    });
  });

  el.gameSelect.addEventListener("change", () => {
    savePrefs();
    refreshRomPreview();
  });

  el.nameInput.addEventListener("change", savePrefs);
  el.ipInput.addEventListener("change", savePrefs);

  function isSoloHost() {
    if (state.connectionState !== "connected" || state.currentRoomId === null) return false;
    if (el.roomInput.value.trim() !== state.currentRoomId) return false;
    const active = state.rooms.find((r) => r.id === state.currentRoomId);
    return Boolean(active && active.count === 1);
  }

  function handleRoomSettingChange() {
    if (!isSoloHost()) return;
    Host.call("updateRoomSettings", {
      maxPlayers: parseInt(el.maxPlayersSelect.value, 10) || 4,
      damageLevel: parseInt(el.damageSelect.value, 10) || state.defaultDamageLevel,
      timer: parseInt(el.timerSelect.value, 10) || state.defaultTimer,
    });
  }

  el.maxPlayersSelect.addEventListener("change", handleRoomSettingChange);
  el.damageSelect.addEventListener("change", handleRoomSettingChange);
  el.timerSelect.addEventListener("change", handleRoomSettingChange);

  el.joinBtn.addEventListener("click", () => {
    savePrefs();
    Host.call("joinRoom", {
      roomId: el.roomInput.value.trim(),
      name: el.nameInput.value.trim() || "Player",
      ip: el.ipInput.value.trim(),
      maxPlayers: parseInt(el.maxPlayersSelect.value, 10) || 4,
      useRelay: Boolean(el.relayCheckbox.checked),
      game: state.connectedGame || el.gameSelect.value || state.defaultGame,
      damageLevel: parseInt(el.damageSelect.value, 10) || state.defaultDamageLevel,
      timer: parseInt(el.timerSelect.value, 10) || state.defaultTimer,
    });
  });

  el.leaveBtn.addEventListener("click", () => {
    Host.call("leaveRoom");
  });

  el.readyBtn.addEventListener("click", () => {
    Host.call("toggleReady");
  });

  el.pickFolderBtn.addEventListener("click", () => {
    Host.call("pickRomFolder");
  });

  el.modalOkBtn.addEventListener("click", closeModal);
  el.modalBackdrop.addEventListener("click", (ev) => {
    if (ev.target === el.modalBackdrop) closeModal();
  });
  document.addEventListener("keydown", (ev) => {
    if (!el.modalBackdrop.classList.contains("hidden") && (ev.key === "Escape" || ev.key === "Enter")) {
      ev.preventDefault();
      closeModal();
    }
  });
  window.addEventListener("dragover", (ev) => ev.preventDefault());
  window.addEventListener("drop", (ev) => ev.preventDefault());

  async function init() {
    const initData = await Host.call("getInitialState");
    if (initData) {
      state.appVersion = initData.appVersion || "";
      state.playVersion = initData.playVersion || "unknown";
      state.platform = initData.platform || "web";
      if (Array.isArray(initData.supportedGames) && initData.supportedGames.length) {
        state.supportedGames = initData.supportedGames;
      }
      if (initData.defaultGame) state.defaultGame = initData.defaultGame;
      if (Array.isArray(initData.damageLevels)) state.damageLevels = initData.damageLevels;
      if (initData.defaultDamageLevel) state.defaultDamageLevel = initData.defaultDamageLevel;
      if (Array.isArray(initData.timerOptions)) state.timerOptions = initData.timerOptions;
      if (initData.defaultTimer) state.defaultTimer = initData.defaultTimer;
      state.serverConfigured = initData.serverConfigured !== false;

      if (state.appVersion) {
        document.title = "GSD Lobby v" + state.appVersion;
      }

      const saved = Object.assign({}, loadSavedPrefs(), initData.savedPrefs || {});
      const installed = Array.isArray(initData.installedGames) ? initData.installedGames : [];
      const chosenGame =
        (saved.game && state.supportedGames.includes(saved.game) && saved.game) ||
        (installed.length > 0 ? installed[0] : state.defaultGame);

      populateSelect(el.gameSelect, state.supportedGames, chosenGame);
      populateSelect(el.damageSelect, state.damageLevels, state.defaultDamageLevel);
      populateSelect(el.timerSelect, state.timerOptions, state.defaultTimer);

      if (saved.name) el.nameInput.value = saved.name;
      if (saved.ip) el.ipInput.value = saved.ip;

      if (state.platform === "android") {
        el.pickFolderBtn.classList.remove("hidden");
      }

      if (!state.serverConfigured) {
        el.configWarning.textContent = "Lobby server is not configured in this build.";
        el.configWarning.classList.remove("hidden");
      }
    }

    updateConnectionUI();
    await refreshRomPreview();
    renderRooms();
  }

  // Wait for pywebview API if running on Windows desktop; run immediately on Android WebView
  if (Host.isAndroid()) {
    init();
  } else if (Host.isPyWebView()) {
    init();
  } else {
    window.addEventListener("pywebviewready", () => {
      init();
    });
    // Fallback for plain browser preview
    window.setTimeout(() => {
      if (!Host.isPyWebView() && !Host.isAndroid()) {
        init();
      }
    }, 300);
  }
})();
