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
    selfMemberId: null,
    p2pPeerStatus: {},
    relayAvailable: true,
  };

  // DOM elements
  const el = {
    playVersionBadge: document.getElementById("play-version-badge"),
    updateBanner: document.getElementById("update-banner"),
    updateTitle: document.getElementById("update-title"),
    updateNotes: document.getElementById("update-notes"),
    updateBtn: document.getElementById("update-btn"),
    updateDismissBtn: document.getElementById("update-dismiss-btn"),
    updateProgress: document.getElementById("update-progress"),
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
    roomModeSelect: document.getElementById("room-mode-select"),
    maxPlayersField: document.getElementById("max-players-field"),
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
    replaysBtn: document.getElementById("replays-btn"),
    replaysModalBackdrop: document.getElementById("replays-modal-backdrop"),
    replaysImportBtn: document.getElementById("replays-import-btn"),
    replaysFolderBtn: document.getElementById("replays-folder-btn"),
    replaysRefreshBtn: document.getElementById("replays-refresh-btn"),
    replaysCloseX: document.getElementById("replays-close-x"),
    replaysCloseBtn: document.getElementById("replays-close-btn"),
    saveReplaysCheckbox: document.getElementById("save-replays-checkbox"),
    maxReplaysInput: document.getElementById("max-replays-input"),
    replaysList: document.getElementById("replays-list"),
    texturesBtn: document.getElementById("textures-btn"),
    texturesModalBackdrop: document.getElementById("textures-modal-backdrop"),
    texturesFolderBtn: document.getElementById("textures-folder-btn"),
    texturesRefreshBtn: document.getElementById("textures-refresh-btn"),
    texturesCloseX: document.getElementById("textures-close-x"),
    texturesCloseBtn: document.getElementById("textures-close-btn"),
    hdTexturesCheckbox: document.getElementById("hd-textures-checkbox"),
    texturesStatusBadge: document.getElementById("textures-status-badge"),
    texturesInstalledVal: document.getElementById("textures-installed-val"),
    texturesLatestVal: document.getElementById("textures-latest-val"),
    texturesNotes: document.getElementById("textures-notes"),
    texturesProgressBox: document.getElementById("textures-progress-box"),
    texturesProgressText: document.getElementById("textures-progress-text"),
    texturesProgress: document.getElementById("textures-progress"),
    texturesDownloadBtn: document.getElementById("textures-download-btn"),
    texturesUninstallBtn: document.getElementById("textures-uninstall-btn"),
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

  function getClampedMaxReplays() {
    const raw = el.maxReplaysInput ? parseInt(el.maxReplaysInput.value, 10) : 20;
    if (Number.isNaN(raw)) return 20;
    return Math.max(1, Math.min(100, raw));
  }

  function savePrefs() {
    const maxReplays = getClampedMaxReplays();
    if (el.maxReplaysInput) el.maxReplaysInput.value = String(maxReplays);
    const prefs = {
      name: el.nameInput.value.trim() || "Player",
      ip: el.ipInput.value.trim(),
      game: el.gameSelect.value,
      saveReplays: el.saveReplaysCheckbox ? Boolean(el.saveReplaysCheckbox.checked) : false,
      maxReplays,
    };
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    } catch (_e) {}
    Host.call("savePrefs", prefs);
  }

  function formatDuration(sec) {
    const s = Math.max(0, parseInt(sec, 10) || 0);
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return m + "m " + String(rem).padStart(2, "0") + "s";
  }

  function formatReplayDate(tsSec) {
    if (!tsSec) return "";
    try {
      const d = new Date(Number(tsSec) * 1000);
      const y = d.getFullYear();
      const mo = String(d.getMonth() + 1).padStart(2, "0");
      const da = String(d.getDate()).padStart(2, "0");
      const hh = String(d.getHours()).padStart(2, "0");
      const mm = String(d.getMinutes()).padStart(2, "0");
      return y + "-" + mo + "-" + da + " " + hh + ":" + mm;
    } catch (_e) {
      return "";
    }
  }

  function formatSizeMb(bytes) {
    const b = Number(bytes) || 0;
    if (b <= 0) return "";
    return (b / (1024 * 1024)).toFixed(1) + " MB";
  }

  function createSvgIcon(kind) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    if (kind === "eye") {
      const p = document.createElementNS(ns, "path");
      p.setAttribute("d", "M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z");
      const c = document.createElementNS(ns, "circle");
      c.setAttribute("cx", "12");
      c.setAttribute("cy", "12");
      c.setAttribute("r", "3");
      svg.appendChild(p);
      svg.appendChild(c);
    } else if (kind === "share") {
      const nodes = [
        [18, 5],
        [6, 12],
        [18, 19],
      ];
      nodes.forEach(([cx, cy]) => {
        const c = document.createElementNS(ns, "circle");
        c.setAttribute("cx", String(cx));
        c.setAttribute("cy", String(cy));
        c.setAttribute("r", "3");
        svg.appendChild(c);
      });
      const lines = [
        [8.59, 13.51, 15.42, 17.49],
        [15.41, 6.51, 8.59, 10.49],
      ];
      lines.forEach(([x1, y1, x2, y2]) => {
        const l = document.createElementNS(ns, "line");
        l.setAttribute("x1", String(x1));
        l.setAttribute("y1", String(y1));
        l.setAttribute("x2", String(x2));
        l.setAttribute("y2", String(y2));
        svg.appendChild(l);
      });
    }
    return svg;
  }

  function updateReplaysButtonCount(count) {
    if (!el.replaysBtn) return;
    const n = Number(count) || 0;
    el.replaysBtn.textContent = n > 0 ? "\u25B6 Replays (" + n + ")" : "\u25B6 Replays";
  }

  function renderReplaysList(replays) {
    if (!el.replaysList) return;
    el.replaysList.innerHTML = "";
    const items = Array.isArray(replays) ? replays : [];
    updateReplaysButtonCount(items.length);
    if (items.length === 0) {
      const empty = document.createElement("div");
      empty.className = "replays-empty";
      const enabled = el.saveReplaysCheckbox ? el.saveReplaysCheckbox.checked : false;
      empty.textContent = enabled
        ? "No saved replays yet. Finished matches will be saved automatically."
        : "Replay saving is turned off.";
      el.replaysList.appendChild(empty);
      return;
    }
    items.forEach((r) => {
      const row = document.createElement("div");
      row.className = "replay-item";

      const info = document.createElement("div");
      info.className = "replay-info";

      const matchup = document.createElement("div");
      matchup.className = "replay-matchup";

      const res = String(r.result || "").toUpperCase();
      if (res) {
        const resBadge = document.createElement("span");
        resBadge.className =
          "badge " +
          (res === "WIN" ? "replay-badge-win" : res === "LOSS" ? "replay-badge-loss" : "replay-badge-tie");
        resBadge.textContent = res;
        matchup.appendChild(resBadge);
      }

      const blue = String(r.teamBlue || "").trim();
      const red = String(r.teamRed || "").trim();
      if (blue && red) {
        const bSpan = document.createElement("span");
        bSpan.className = "replay-blue";
        bSpan.textContent = blue;
        const vsSpan = document.createElement("span");
        vsSpan.className = "replay-vs";
        vsSpan.textContent = "vs";
        const rSpan = document.createElement("span");
        rSpan.className = "replay-red";
        rSpan.textContent = red;
        matchup.appendChild(bSpan);
        matchup.appendChild(vsSpan);
        matchup.appendChild(rSpan);
      } else {
        const titleSpan = document.createElement("span");
        titleSpan.textContent = blue || r.fileName || "Match Replay";
        matchup.appendChild(titleSpan);
      }

      const meta = document.createElement("div");
      meta.className = "replay-meta";
      const metaBits = [];
      const dt = formatReplayDate(r.createdAt);
      if (dt) metaBits.push(dt);
      if (r.mode) metaBits.push(r.mode);
      if (r.game) metaBits.push(r.game);
      if (typeof r.durationSec === "number") metaBits.push(formatDuration(r.durationSec));
      const sz = formatSizeMb(r.sizeBytes);
      if (sz) metaBits.push(sz);
      meta.textContent = metaBits.join(" · ");

      info.appendChild(matchup);
      info.appendChild(meta);

      const actions = document.createElement("div");
      actions.className = "replay-actions";

      const pinBtn = document.createElement("button");
      pinBtn.type = "button";
      const isPinned = Boolean(r.pinned);
      pinBtn.className = "btn btn-ghost btn-sm btn-icon btn-pin" + (isPinned ? " pinned" : "");
      pinBtn.title = isPinned ? "Unpin (allow auto-delete)" : "Pin (keep forever)";
      pinBtn.setAttribute("aria-label", pinBtn.title);
      pinBtn.textContent = isPinned ? "\u2605" : "\u2606";
      pinBtn.addEventListener("click", async () => {
        const out = await Host.call("togglePinReplay", { fileName: r.fileName });
        if (out && Array.isArray(out.replays)) {
          renderReplaysList(out.replays);
        } else {
          refreshReplays();
        }
      });

      const watchBtn = document.createElement("button");
      watchBtn.type = "button";
      watchBtn.className = "btn btn-primary btn-sm btn-icon";
      watchBtn.title = "Watch replay";
      watchBtn.setAttribute("aria-label", "Watch replay");
      watchBtn.appendChild(createSvgIcon("eye"));
      watchBtn.addEventListener("click", () => {
        Host.call("watchReplay", { fileName: r.fileName });
      });

      actions.appendChild(pinBtn);
      if (state.platform === "android") {
        const shareBtn = document.createElement("button");
        shareBtn.type = "button";
        shareBtn.className = "btn btn-ghost btn-sm btn-icon";
        shareBtn.title = "Share replay";
        shareBtn.setAttribute("aria-label", "Share replay");
        shareBtn.appendChild(createSvgIcon("share"));
        shareBtn.addEventListener("click", () => {
          Host.call("shareReplay", { fileName: r.fileName });
        });
        actions.appendChild(shareBtn);
      }

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-ghost btn-sm btn-icon";
      delBtn.title = "Delete replay";
      delBtn.setAttribute("aria-label", "Delete replay");
      delBtn.textContent = "\u00d7";
      delBtn.addEventListener("click", async () => {
        const out = await Host.call("deleteReplay", { fileName: r.fileName });
        if (out && Array.isArray(out.replays)) {
          renderReplaysList(out.replays);
        } else {
          refreshReplays();
        }
      });

      actions.appendChild(watchBtn);
      actions.appendChild(delBtn);
      row.appendChild(info);
      row.appendChild(actions);
      el.replaysList.appendChild(row);
    });
  }

  async function refreshReplays() {
    const res = await Host.call("listReplays");
    renderReplaysList(res && Array.isArray(res.replays) ? res.replays : []);
  }

  function openReplaysModal() {
    if (!el.replaysModalBackdrop) return;
    el.replaysModalBackdrop.classList.remove("hidden");
    refreshReplays();
  }

  function closeReplaysModal() {
    if (!el.replaysModalBackdrop) return;
    el.replaysModalBackdrop.classList.add("hidden");
  }

  let texturePackState = {
    installedVersion: "",
    fileCount: 0,
    totalBytes: 0,
    enabled: false,
    busy: false,
    latest: null,
    checked: false,
    checkError: "",
  };

  function compareSemverStr(a, b) {
    const parse = (s) => {
      const m = String(s || "").trim().replace(/^v/i, "").match(/^(\d+)\.(\d+)\.(\d+)/);
      return m ? [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10)] : null;
    };
    const pa = parse(a);
    const pb = parse(b);
    if (!pa || !pb) return 0;
    for (let i = 0; i < 3; i++) {
      if (pa[i] !== pb[i]) return pa[i] > pb[i] ? 1 : -1;
    }
    return 0;
  }

  function renderTexturePackUI() {
    const st = texturePackState;
    const hasFiles = st.fileCount > 0;
    const latestVer = st.latest && st.latest.version ? st.latest.version : "";
    const hasUpdate = Boolean(
      latestVer &&
      (!hasFiles || (st.installedVersion && compareSemverStr(latestVer, st.installedVersion) > 0))
    );

    if (el.texturesBtn) {
      el.texturesBtn.classList.toggle("has-update", Boolean(hasFiles && hasUpdate));
      el.texturesBtn.textContent = hasFiles && hasUpdate ? "HD Pack \u2191" : "HD Pack";
    }
    if (el.hdTexturesCheckbox) {
      el.hdTexturesCheckbox.checked = Boolean(st.enabled);
      el.hdTexturesCheckbox.disabled = st.busy;
    }
    if (el.texturesStatusBadge) {
      el.texturesStatusBadge.classList.remove("badge-muted", "badge-ok", "badge-warn");
      if (hasFiles && hasUpdate) {
        el.texturesStatusBadge.classList.add("badge-warn");
        el.texturesStatusBadge.textContent = "Update v" + latestVer;
      } else if (hasFiles) {
        el.texturesStatusBadge.classList.add("badge-ok");
        el.texturesStatusBadge.textContent = st.installedVersion ? "v" + st.installedVersion : "Installed";
      } else {
        el.texturesStatusBadge.classList.add("badge-muted");
        el.texturesStatusBadge.textContent = "Not installed";
      }
    }
    if (el.texturesInstalledVal) {
      if (hasFiles) {
        const verLabel = st.installedVersion ? "v" + st.installedVersion + " \u00b7 " : "";
        const szLabel = st.totalBytes > 0 ? " (" + formatSizeMb(st.totalBytes) + ")" : "";
        el.texturesInstalledVal.textContent = verLabel + st.fileCount + " files" + szLabel;
      } else {
        el.texturesInstalledVal.textContent = "Not installed";
      }
    }
    if (el.texturesLatestVal) {
      if (st.latest && latestVer) {
        const sz = st.latest.size > 0 ? " (" + formatSizeMb(st.latest.size) + ")" : "";
        el.texturesLatestVal.textContent = "v" + latestVer + sz;
      } else if (st.checkError) {
        el.texturesLatestVal.textContent = st.checkError;
      } else if (st.checked) {
        el.texturesLatestVal.textContent = "No release published yet";
      } else {
        el.texturesLatestVal.textContent = "Checking GitHub...";
      }
    }
    if (el.texturesNotes) {
      const notes = st.latest && st.latest.notes ? String(st.latest.notes).trim() : "";
      if (notes) {
        el.texturesNotes.textContent = notes;
        el.texturesNotes.classList.remove("hidden");
      } else {
        el.texturesNotes.textContent = "";
        el.texturesNotes.classList.add("hidden");
      }
    }
    if (el.texturesDownloadBtn) {
      el.texturesDownloadBtn.disabled = st.busy || !st.latest || !latestVer;
      if (st.busy) {
        el.texturesDownloadBtn.textContent = "Working...";
      } else if (!hasFiles) {
        el.texturesDownloadBtn.textContent = "Download";
      } else if (hasUpdate) {
        el.texturesDownloadBtn.textContent = "Update to v" + latestVer;
      } else {
        el.texturesDownloadBtn.textContent = "Reinstall";
      }
    }
    if (el.texturesUninstallBtn) {
      el.texturesUninstallBtn.classList.toggle("hidden", !hasFiles);
      el.texturesUninstallBtn.disabled = st.busy;
    }
    if (el.texturesRefreshBtn) {
      el.texturesRefreshBtn.disabled = st.busy;
    }
  }

  async function refreshTexturePackStatus(alsoCheckRemote) {
    const res = await Host.call("getTexturePackStatus");
    if (res && res.ok) {
      texturePackState.installedVersion = res.installedVersion || "";
      texturePackState.fileCount = Number(res.fileCount) || 0;
      texturePackState.totalBytes = Number(res.totalBytes) || 0;
      texturePackState.enabled = Boolean(res.enabled);
      texturePackState.busy = Boolean(res.busy);
      if (res.latest) {
        texturePackState.latest = res.latest;
        texturePackState.checked = true;
      }
    }
    renderTexturePackUI();
    if (alsoCheckRemote) {
      texturePackState.checked = false;
      texturePackState.checkError = "";
      renderTexturePackUI();
      Host.call("checkTexturePackUpdate");
    }
  }

  function openTexturesModal() {
    if (!el.texturesModalBackdrop) return;
    el.texturesModalBackdrop.classList.remove("hidden");
    if (!texturePackState.busy && el.texturesProgressBox) {
      el.texturesProgressBox.classList.add("hidden");
      el.texturesProgressBox.classList.remove("textures-error");
    }
    refreshTexturePackStatus(!texturePackState.latest);
  }

  function closeTexturesModal() {
    if (!el.texturesModalBackdrop || texturePackState.busy) return;
    el.texturesModalBackdrop.classList.add("hidden");
  }

  function handleTexturePackEvent(data) {
    const status = data.status;
    if (status === "checked") {
      texturePackState.checked = true;
      texturePackState.latest = data.latest || null;
      texturePackState.checkError = data.error || "";
      renderTexturePackUI();
    } else if (status === "downloading" || status === "installing") {
      texturePackState.busy = true;
      if (el.texturesProgressBox) {
        el.texturesProgressBox.classList.remove("hidden", "textures-error");
      }
      if (el.texturesProgressText) {
        el.texturesProgressText.textContent = data.message || (status === "downloading" ? "Downloading..." : "Installing...");
      }
      if (el.texturesProgress) {
        el.texturesProgress.classList.remove("hidden");
        el.texturesProgress.value = typeof data.percent === "number" ? Math.max(0, Math.min(100, data.percent)) : 0;
      }
      renderTexturePackUI();
    } else if (status === "installed") {
      texturePackState.busy = false;
      if (el.texturesProgressBox) {
        el.texturesProgressBox.classList.remove("hidden", "textures-error");
      }
      if (el.texturesProgressText) {
        el.texturesProgressText.textContent = data.message || "HD Texture Pack installed!";
      }
      if (el.texturesProgress) {
        el.texturesProgress.value = 100;
      }
      refreshTexturePackStatus(false);
    } else if (status === "error") {
      texturePackState.busy = false;
      if (el.texturesProgressBox) {
        el.texturesProgressBox.classList.remove("hidden");
        el.texturesProgressBox.classList.add("textures-error");
      }
      if (el.texturesProgressText) {
        el.texturesProgressText.textContent = data.message || "Download failed.";
      }
      if (el.texturesProgress) {
        el.texturesProgress.classList.add("hidden");
      }
      renderTexturePackUI();
    }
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

  let updateState = {
    available: false,
    busy: false,
    dismissed: false,
    version: "",
    notes: "",
  };

  function handleUpdateEvent(data) {
    if (!data || !el.updateBanner) return;
    const status = data.status || "";
    if (status === "available") {
      updateState.available = true;
      updateState.busy = false;
      updateState.version = data.version || "";
      updateState.notes = (data.notes || "").trim();
      if (data.forceShow) updateState.dismissed = false;
      if (updateState.dismissed) return;
      el.updateBanner.classList.remove("hidden", "update-error");
      el.updateTitle.textContent = "Update available: v" + updateState.version;
      if (updateState.notes) {
        el.updateNotes.textContent = updateState.notes;
        el.updateNotes.classList.remove("hidden");
      } else {
        el.updateNotes.classList.add("hidden");
      }
      el.updateBtn.textContent = "Update";
      el.updateBtn.disabled = false;
      el.updateBtn.classList.remove("hidden");
      el.updateDismissBtn.classList.remove("hidden");
      el.updateProgress.classList.add("hidden");
    } else if (status === "downloading" || status === "installing") {
      updateState.busy = true;
      updateState.dismissed = false;
      el.updateBanner.classList.remove("hidden", "update-error");
      el.updateTitle.textContent = data.message || (status === "downloading" ? "Downloading update..." : "Installing update...");
      el.updateNotes.classList.add("hidden");
      el.updateBtn.disabled = true;
      el.updateBtn.textContent = status === "downloading" ? "Downloading..." : "Installing...";
      el.updateDismissBtn.classList.add("hidden");
      if (typeof data.percent === "number" && data.percent >= 0) {
        el.updateProgress.value = Math.max(0, Math.min(100, data.percent));
        el.updateProgress.classList.remove("hidden");
      } else {
        el.updateProgress.classList.add("hidden");
      }
    } else if (status === "ready") {
      updateState.busy = false;
      el.updateBanner.classList.remove("hidden", "update-error");
      el.updateTitle.textContent = data.message || "Update ready";
      el.updateBtn.textContent = "Install";
      el.updateBtn.disabled = false;
      el.updateDismissBtn.classList.remove("hidden");
      el.updateProgress.classList.add("hidden");
    } else if (status === "error") {
      updateState.busy = false;
      el.updateBanner.classList.remove("hidden");
      el.updateBanner.classList.add("update-error");
      el.updateTitle.textContent = data.message || "Update failed";
      el.updateNotes.classList.add("hidden");
      el.updateBtn.textContent = "Retry";
      el.updateBtn.disabled = false;
      el.updateBtn.classList.toggle("hidden", !updateState.available);
      el.updateDismissBtn.classList.remove("hidden");
      el.updateProgress.classList.add("hidden");
    } else if (status === "up_to_date") {
      updateState.available = false;
      updateState.busy = false;
      el.updateBanner.classList.add("hidden");
    }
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

  function getSelectedRoomModeInfo() {
    const val = el.roomModeSelect ? el.roomModeSelect.value : "standard";
    if (val === "queue_4") return { roomType: "queue", activeSeats: 4 };
    if (val === "queue_2") return { roomType: "queue", activeSeats: 2 };
    return { roomType: "standard", activeSeats: parseInt(el.maxPlayersSelect.value, 10) || 4 };
  }

  let lastModeIsQueue = false;

  function updateRoomModeUI(preferredMaxPlayers) {
    const modeInfo = getSelectedRoomModeInfo();
    const isQueue = modeInfo.roomType === "queue";
    if (el.maxPlayersField) el.maxPlayersField.classList.remove("hidden");
    const minP = isQueue ? modeInfo.activeSeats : 2;
    const maxP = isQueue ? 8 : 4;
    const opts = [];
    for (let n = minP; n <= maxP; n++) opts.push(n);
    const curVal = parseInt(el.maxPlayersSelect.value, 10);
    let nextVal;
    if (Number.isInteger(preferredMaxPlayers) && preferredMaxPlayers >= minP && preferredMaxPlayers <= maxP) {
      nextVal = preferredMaxPlayers;
    } else if (isQueue !== lastModeIsQueue) {
      nextVal = isQueue ? 8 : 4;
    } else if (Number.isInteger(curVal) && curVal >= minP && curVal <= maxP) {
      nextVal = curVal;
    } else {
      nextVal = isQueue ? Math.max(minP, Math.min(maxP, curVal || 8)) : 4;
    }
    populateSelect(el.maxPlayersSelect, opts, nextVal);
    lastModeIsQueue = isQueue;
    if (isQueue) {
      if (state.relayAvailable) {
        el.relayCheckbox.checked = true;
      }
      el.relayCheckbox.disabled = true;
      el.relayLabel.classList.add("disabled");
    } else {
      el.relayCheckbox.disabled = !state.relayAvailable;
      el.relayLabel.classList.toggle("disabled", !state.relayAvailable);
    }
  }

  function stripPlayGitSuffix(ver) {
    return String(ver || "")
      .trim()
      .replace(/^v/i, "")
      .replace(/-\d+-g[0-9a-f]+(?:-dirty)?$/i, "");
  }

  function isVersionMismatch(roomPlayVer) {
    return Boolean(
      roomPlayVer &&
        roomPlayVer !== "unknown" &&
        !String(roomPlayVer).endsWith("+") &&
        state.playVersion &&
        stripPlayGitSuffix(roomPlayVer) !== stripPlayGitSuffix(state.playVersion)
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
    let selectedRoom = null;
    filtered.forEach((r) => {
      if (r.id === state.currentRoomId) activeRoom = r;
      if (r.id === state.selectedRoomId) selectedRoom = r;

      const isQueue = r.roomType === "queue";
      const activeSeats = r.activeSeats || (r.maxPlayers || 4);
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

      if (isQueue) {
        const qTag = document.createElement("span");
        qTag.className = "tag tag-mode-queue";
        qTag.textContent = activeSeats === 2 ? "Queue 1v1" : "Queue 2v2";
        tags.appendChild(qTag);
        if (r.sessionActive) {
          const liveTag = document.createElement("span");
          liveTag.className = "tag tag-live";
          liveTag.textContent = "LIVE";
          tags.appendChild(liveTag);
        }
      } else {
        const modeTag = document.createElement("span");
        modeTag.className = "tag " + (useRelay ? "tag-mode-relay" : "tag-mode-p2p");
        modeTag.textContent = useRelay ? "Relay" : "P2P";
        tags.appendChild(modeTag);
      }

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
        if (el.roomModeSelect) {
          el.roomModeSelect.value = isQueue ? (activeSeats === 2 ? "queue_2" : "queue_4") : "standard";
        }
        if (state.relayAvailable) {
          el.relayCheckbox.checked = isQueue ? true : useRelay;
        }
        if (state.damageLevels.includes(dmg)) el.damageSelect.value = String(dmg);
        if (state.timerOptions.includes(tmr)) el.timerSelect.value = String(tmr);
        updateRoomModeUI(maxP);
        renderRooms();
      });

      el.roomsList.appendChild(item);
    });

    if (activeRoom) {
      renderActiveRoom(activeRoom, false);
    } else if (checkLeftRoom && state.currentRoomId !== null) {
      handleLeftRoom();
    } else if (state.currentRoomId === null) {
      renderActiveRoom(selectedRoom, Boolean(selectedRoom));
    }
  }

  function renderActiveRoom(room, isPreview) {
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
    el.leaveBtn.disabled = Boolean(isPreview);

    const isQueue = room.roomType === "queue";
    const activeSeats = room.activeSeats || (room.maxPlayers || 4);
    const maxP = room.maxPlayers || 4;
    const playVer = room.playVersion || "unknown";
    const useRelay = Boolean(room.useRelay);
    const mode = isQueue ? (activeSeats === 2 ? "Queue 1v1" : "Queue 2v2") : (useRelay ? "Relay" : "P2P");
    const dmg = room.damageLevel != null ? room.damageLevel : state.defaultDamageLevel;
    const tmr = room.timer != null ? room.timer : state.defaultTimer;
    const hashPart = room.romHash ? "  [" + room.romHash + "]" : "";
    const livePart = isQueue && room.sessionActive ? "  [LIVE]" : "";

    el.activeRoomHeader.textContent =
      (isPreview ? "Preview: " : "Room: ") + room.id + " (" + room.count + "/" + maxP + ")  [" + mode + "]" + livePart + "  [Dmg " + dmg + " | " + tmr + "s]" + hashPart + "  [Play! " + playVer + "]";

    el.playersList.innerHTML = "";
    if (isQueue) {
      const seatsLabel = document.createElement("div");
      seatsLabel.className = "queue-section-label";
      seatsLabel.textContent = "Active Cabinets (" + activeSeats + " Seats)";
      el.playersList.appendChild(seatsLabel);

      (room.seats || []).forEach((s) => {
        const row = document.createElement("div");
        row.className = "player-row" + (s.occupied ? "" : " seat-open");

        const info = document.createElement("div");
        info.className = "player-info";

        const slotSpan = document.createElement("span");
        slotSpan.className = "player-slot";
        slotSpan.textContent = "C" + s.slot;
        info.appendChild(slotSpan);

        const nameSpan = document.createElement("span");
        nameSpan.className = "player-name";
        nameSpan.textContent = s.occupied ? s.name : "(Open Seat)";
        info.appendChild(nameSpan);

        if (s.occupied && typeof s.rttMs === "number" && !Number.isNaN(s.rttMs)) {
          const netSpan = document.createElement("span");
          netSpan.className = "player-net";
          netSpan.textContent = "(" + Math.round(s.rttMs) + "ms)";
          info.appendChild(netSpan);
        }

        const st = document.createElement("span");
        if (!s.occupied) {
          st.className = "player-state waiting";
          st.textContent = "OPEN";
        } else if (room.sessionActive) {
          if (s.playState === "active") {
            st.className = "player-state ready";
            st.textContent = "PLAYING";
          } else if (s.playState === "booting") {
            st.className = "player-state standby";
            st.textContent = "BOOTING";
          } else {
            st.className = "player-state ready";
            st.textContent = "SEATED";
          }
        } else {
          st.className = "player-state waiting";
          st.textContent = "SEATED";
        }

        row.appendChild(info);
        row.appendChild(st);
        el.playersList.appendChild(row);
      });

      const queueEntries = room.queue || [];
      if (queueEntries.length > 0) {
        const qLabel = document.createElement("div");
        qLabel.className = "queue-section-label";
        qLabel.textContent = "Waiting Queue (" + queueEntries.length + ")";
        el.playersList.appendChild(qLabel);

        queueEntries.forEach((q) => {
          const row = document.createElement("div");
          row.className = "player-row";

          const info = document.createElement("div");
          info.className = "player-info";

          const posSpan = document.createElement("span");
          posSpan.className = "player-slot";
          posSpan.textContent = "#" + q.pos;
          info.appendChild(posSpan);

          const nameSpan = document.createElement("span");
          nameSpan.className = "player-name";
          nameSpan.textContent = q.name;
          info.appendChild(nameSpan);

          if (typeof q.rttMs === "number" && !Number.isNaN(q.rttMs)) {
            const netSpan = document.createElement("span");
            netSpan.className = "player-net";
            netSpan.textContent = "(" + Math.round(q.rttMs) + "ms)";
            info.appendChild(netSpan);
          }

          const st = document.createElement("span");
          if (q.pos === 1 && room.sessionActive) {
            st.className = "player-state next-up";
            st.textContent = q.playState === "observing" ? "NEXT · SPECTATING" : q.playState === "standby" ? "NEXT · STANDBY" : q.playState === "booting" ? "NEXT · BOOTING" : "NEXT UP";
          } else if (room.sessionActive && q.playState === "observing") {
            st.className = "player-state next-up";
            st.textContent = "SPECTATING";
          } else if (room.sessionActive && q.playState === "standby") {
            st.className = "player-state standby";
            st.textContent = "STANDBY";
          } else if (room.sessionActive && q.playState === "booting") {
            st.className = "player-state standby";
            st.textContent = "BOOTING";
          } else {
            st.className = "player-state waiting";
            st.textContent = q.pos === 1 ? "NEXT UP" : "QUEUED";
          }

          row.appendChild(info);
          row.appendChild(st);
          el.playersList.appendChild(row);
        });
      }

      if (isPreview) {
        el.readyBtn.disabled = true;
        el.readyBtn.classList.remove("ready-enabled");
        el.readyBtn.textContent = "PREVIEW — CLICK JOIN TO ENTER";
        return;
      }

      if (room.sessionActive) {
        const myPlayer =
          state.selfMemberId != null
            ? (room.players || []).find((p) => p.memberId === state.selfMemberId) || null
            : null;
        const myPlayState = myPlayer ? myPlayer.playState || "idle" : "idle";
        if (myPlayState !== "idle") {
          el.readyBtn.disabled = true;
          el.readyBtn.classList.remove("ready-enabled");
          if (myPlayState === "booting") el.readyBtn.textContent = "LAUNCHING...";
          else if (myPlayState === "observing") el.readyBtn.textContent = "SPECTATING";
          else if (myPlayState === "standby") el.readyBtn.textContent = "IN QUEUE (STANDBY)";
          else el.readyBtn.textContent = "IN GAME";
        } else {
          const hasOpenSeat = (room.seats || []).some((s) => !s.occupied);
          const isSeated =
            state.selfMemberId != null
              ? (room.seats || []).some((s) => s.occupied && s.memberId === state.selfMemberId)
              : (room.queue || []).length === 0;
          el.readyBtn.disabled = false;
          el.readyBtn.classList.add("ready-enabled");
          el.readyBtn.textContent = hasOpenSeat || isSeated ? "JOIN GAME" : "QUEUE & SPECTATE";
        }
      } else if (room.count >= 1) {
        const myName = el.nameInput.value.trim() || "Player";
        const hostPlayer = room.players && room.players[0] ? room.players[0] : null;
        const isHost =
          room.count === 1 ||
          (state.selfMemberId != null && hostPlayer && hostPlayer.memberId != null
            ? hostPlayer.memberId === state.selfMemberId
            : state.p2pSelfSlot === 1 || (hostPlayer && hostPlayer.name === myName && hostPlayer.slot === 1));
        if (isHost) {
          el.readyBtn.disabled = false;
          el.readyBtn.classList.add("ready-enabled");
          el.readyBtn.textContent = "START GAME";
        } else {
          el.readyBtn.disabled = true;
          el.readyBtn.classList.remove("ready-enabled");
          el.readyBtn.textContent = "WAITING FOR HOST...";
        }
      } else {
        el.readyBtn.disabled = true;
        el.readyBtn.classList.remove("ready-enabled");
        el.readyBtn.textContent = "WAITING FOR PLAYERS...";
      }
      return;
    }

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
      } else if (!isPreview) {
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

    if (isPreview) {
      el.readyBtn.disabled = true;
      el.readyBtn.classList.remove("ready-enabled");
      el.readyBtn.textContent = "PREVIEW — CLICK JOIN TO ENTER";
    } else if (room.count === maxP) {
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
          state.selfMemberId = null;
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
        if (typeof data.selfMemberId === "number") {
          state.selfMemberId = data.selfMemberId;
        }
        if (!state.relayAvailable) {
          el.relayCheckbox.checked = false;
        }
        updateRoomModeUI();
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
        if (typeof data.selfMemberId === "number") {
          state.selfMemberId = data.selfMemberId;
        }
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
        if (/Outdated\s+(client|Play!)/i.test(String(data.message || ""))) {
          Host.call("checkForUpdates", { forceShow: true });
        }
        break;

      case "update":
        handleUpdateEvent(data);
        break;

      case "replays_updated":
        refreshReplays();
        break;

      case "texture_pack":
        handleTexturePackEvent(data);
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
    updateRoomModeUI();
    if (!isSoloHost()) return;
    const modeInfo = getSelectedRoomModeInfo();
    Host.call("updateRoomSettings", {
      roomType: modeInfo.roomType,
      activeSeats: modeInfo.activeSeats,
      maxPlayers: parseInt(el.maxPlayersSelect.value, 10) || 4,
      damageLevel: parseInt(el.damageSelect.value, 10) || state.defaultDamageLevel,
      timer: parseInt(el.timerSelect.value, 10) || state.defaultTimer,
    });
  }

  if (el.roomModeSelect) el.roomModeSelect.addEventListener("change", handleRoomSettingChange);
  el.maxPlayersSelect.addEventListener("change", handleRoomSettingChange);
  el.damageSelect.addEventListener("change", handleRoomSettingChange);
  el.timerSelect.addEventListener("change", handleRoomSettingChange);

  el.joinBtn.addEventListener("click", () => {
    savePrefs();
    const modeInfo = getSelectedRoomModeInfo();
    Host.call("joinRoom", {
      roomId: el.roomInput.value.trim(),
      name: el.nameInput.value.trim() || "Player",
      ip: el.ipInput.value.trim(),
      roomType: modeInfo.roomType,
      activeSeats: modeInfo.activeSeats,
      maxPlayers: parseInt(el.maxPlayersSelect.value, 10) || 4,
      useRelay: modeInfo.roomType === "queue" ? true : Boolean(el.relayCheckbox.checked),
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

  if (el.updateBtn) {
    el.updateBtn.addEventListener("click", () => {
      if (updateState.busy) return;
      Host.call("startUpdate");
    });
  }

  if (el.updateDismissBtn) {
    el.updateDismissBtn.addEventListener("click", () => {
      if (updateState.busy) return;
      updateState.dismissed = true;
      el.updateBanner.classList.add("hidden");
    });
  }

  if (el.replaysBtn) {
    el.replaysBtn.addEventListener("click", openReplaysModal);
  }
  if (el.replaysCloseBtn) {
    el.replaysCloseBtn.addEventListener("click", closeReplaysModal);
  }
  if (el.replaysCloseX) {
    el.replaysCloseX.addEventListener("click", closeReplaysModal);
  }
  if (el.replaysRefreshBtn) {
    el.replaysRefreshBtn.addEventListener("click", refreshReplays);
  }
  if (el.replaysImportBtn) {
    el.replaysImportBtn.addEventListener("click", async () => {
      const out = await Host.call("importReplay");
      if (out && Array.isArray(out.replays)) {
        renderReplaysList(out.replays);
      }
    });
  }
  if (el.replaysFolderBtn) {
    el.replaysFolderBtn.addEventListener("click", () => Host.call("openReplaysFolder"));
  }
  if (el.saveReplaysCheckbox) {
    el.saveReplaysCheckbox.addEventListener("change", () => {
      if (el.maxReplaysInput) el.maxReplaysInput.disabled = !el.saveReplaysCheckbox.checked;
      savePrefs();
      if (el.replaysModalBackdrop && !el.replaysModalBackdrop.classList.contains("hidden")) {
        refreshReplays();
      }
    });
  }
  if (el.maxReplaysInput) {
    el.maxReplaysInput.addEventListener("change", savePrefs);
  }
  if (el.replaysModalBackdrop) {
    el.replaysModalBackdrop.addEventListener("click", (ev) => {
      if (ev.target === el.replaysModalBackdrop) closeReplaysModal();
    });
  }

  if (el.texturesBtn) {
    el.texturesBtn.addEventListener("click", openTexturesModal);
  }
  if (el.texturesCloseBtn) {
    el.texturesCloseBtn.addEventListener("click", closeTexturesModal);
  }
  if (el.texturesCloseX) {
    el.texturesCloseX.addEventListener("click", closeTexturesModal);
  }
  if (el.texturesRefreshBtn) {
    el.texturesRefreshBtn.addEventListener("click", () => refreshTexturePackStatus(true));
  }
  if (el.texturesFolderBtn) {
    el.texturesFolderBtn.addEventListener("click", () => Host.call("openTexturesFolder"));
  }
  if (el.hdTexturesCheckbox) {
    el.hdTexturesCheckbox.addEventListener("change", async () => {
      const enabled = Boolean(el.hdTexturesCheckbox.checked);
      const res = await Host.call("setHdTexturesEnabled", { enabled });
      if (res && res.ok) {
        texturePackState.enabled = Boolean(res.enabled);
      }
      renderTexturePackUI();
    });
  }
  if (el.texturesDownloadBtn) {
    el.texturesDownloadBtn.addEventListener("click", () => {
      if (texturePackState.busy) return;
      Host.call("downloadTexturePack");
    });
  }
  if (el.texturesUninstallBtn) {
    el.texturesUninstallBtn.addEventListener("click", async () => {
      if (texturePackState.busy) return;
      const res = await Host.call("removeTexturePack");
      if (res && res.ok) {
        if (el.texturesProgressBox) el.texturesProgressBox.classList.add("hidden");
        refreshTexturePackStatus(false);
      }
    });
  }
  if (el.texturesModalBackdrop) {
    el.texturesModalBackdrop.addEventListener("click", (ev) => {
      if (ev.target === el.texturesModalBackdrop) closeTexturesModal();
    });
  }

  el.modalOkBtn.addEventListener("click", closeModal);
  el.modalBackdrop.addEventListener("click", (ev) => {
    if (ev.target === el.modalBackdrop) closeModal();
  });
  document.addEventListener("keydown", (ev) => {
    if (!el.modalBackdrop.classList.contains("hidden") && (ev.key === "Escape" || ev.key === "Enter")) {
      ev.preventDefault();
      closeModal();
    } else if (el.replaysModalBackdrop && !el.replaysModalBackdrop.classList.contains("hidden") && ev.key === "Escape") {
      ev.preventDefault();
      closeReplaysModal();
    } else if (el.texturesModalBackdrop && !el.texturesModalBackdrop.classList.contains("hidden") && ev.key === "Escape") {
      ev.preventDefault();
      closeTexturesModal();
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
      if (el.saveReplaysCheckbox) {
        el.saveReplaysCheckbox.checked = Boolean(saved.saveReplays);
        if (el.maxReplaysInput) el.maxReplaysInput.disabled = !el.saveReplaysCheckbox.checked;
      }
      if (el.maxReplaysInput) {
        const m = parseInt(saved.maxReplays, 10);
        el.maxReplaysInput.value = String(!Number.isNaN(m) ? Math.max(1, Math.min(100, m)) : 20);
      }

      if (state.platform === "android") {
        el.pickFolderBtn.classList.remove("hidden");
        const hintEl = document.getElementById("replay-controls-hint");
        if (hintEl) {
          hintEl.innerHTML = "Controls: &#9664;/&#9654; POV &middot; &#9650;/&#9660; Speed (0.25x&ndash;2x) &middot; &times; Pause &middot; &#9633; Restart";
        }
      } else if (state.platform === "windows") {
        if (el.replaysFolderBtn) el.replaysFolderBtn.classList.remove("hidden");
        if (el.texturesFolderBtn) el.texturesFolderBtn.classList.remove("hidden");
      }

      if (!state.serverConfigured) {
        el.configWarning.textContent = "Lobby server is not configured in this build.";
        el.configWarning.classList.remove("hidden");
      }
    }

    updateConnectionUI();
    updateRoomModeUI();
    await refreshRomPreview();
    renderRooms();
    refreshReplays();
    refreshTexturePackStatus(true);
    Host.call("checkForUpdates", { forceShow: false });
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
