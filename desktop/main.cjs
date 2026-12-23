"use strict";

const path = require("node:path");
const { BackendProcessController, TOKEN_HEADER, redactText } = require("./backend-process.cjs");
const { confirmStorage, prepareStorage, resolveStorage } = require("./storage-location.cjs");

function isAllowedExternalUrl(rawUrl) {
  try {
    const url = new URL(rawUrl);
    return url.protocol === "https:"
      && url.hostname === "github.com"
      && url.port === ""
      && url.username === ""
      && url.password === ""
      && (
        url.pathname === "/TheAquaEssence/AquaEssence"
        || url.pathname.startsWith("/TheAquaEssence/AquaEssence/")
      );
  } catch {
    return false;
  }
}

function isSameOrigin(rawUrl, origin) {
  try {
    return new URL(rawUrl).origin === origin;
  } catch {
    return false;
  }
}

function addCapabilityHeader(details, callback, origin, launchToken) {
  if (!isSameOrigin(details.url, origin)) {
    callback({ requestHeaders: details.requestHeaders });
    return;
  }
  callback({
    requestHeaders: {
      ...details.requestHeaders,
      [TOKEN_HEADER]: launchToken,
    },
  });
}

function installNavigationPolicy(window, shell, origin) {
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (!isSameOrigin(url, origin) && isAllowedExternalUrl(url)) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });
  window.webContents.on("will-navigate", (event, url) => {
    if (isSameOrigin(url, origin)) return;
    event.preventDefault();
    if (isAllowedExternalUrl(url)) void shell.openExternal(url);
  });
}

function createDesktopRuntime(electron, options = {}) {
  const { app, BrowserWindow, dialog, session, shell } = electron;
  const repositoryRoot = path.resolve(options.repositoryRoot || path.join(__dirname, ".."));
  let backend = null;
  let mainWindow = null;
  let quitting = false;
  let started = false;
  const rollback = options.reactRenderer
    ? " Restart without --react-renderer to use the usual app with the same data folder."
    : "";

  async function start() {
    if (started || quitting) return mainWindow;
    started = true;
    if (options.confirmStorage && !(await options.confirmStorage())) {
      quitting = true;
      app.exit(0);
      return null;
    }
    backend = options.backend || new BackendProcessController({
      repositoryRoot,
      userDataPath: app.getPath("userData"),
      tempPath: path.join(app.getPath("userData"), "temp"),
      isPackaged: app.isPackaged,
      reactRenderer: options.reactRenderer,
      resourcesPath: options.resourcesPath || process.resourcesPath,
    });
    try {
      await backend.start();
    } catch (error) {
      const safeMessage = options.reactRenderer
        ? "The Matching preview could not start. Check the renderer build and backend."
        : redactText(error?.message || "Unknown startup failure", [
          backend.launchToken,
          app.getPath("userData"),
          repositoryRoot,
        ]);
      dialog.showErrorBox(
        "Aqua Essence could not start",
        `${safeMessage}${rollback}\n\n${app.isPackaged
          ? "Reinstall the application if its bundled backend files are missing or damaged. "
            + "If Windows or security software blocked aqua-backend.exe, ask IT to allow it."
          : "Check that the supported Python runtime and project dependencies are installed."}`,
      );
      await shutdownAndExit(1);
      return null;
    }
    try {
      return await openWindow();
    } catch {
      if (!quitting) {
        dialog.showErrorBox("Aqua Essence could not open", "The local window could not load." + rollback);
        await shutdownAndExit(1);
      }
      return null;
    }
  }

  async function openWindow() {
    const origin = new URL(backend.baseUrl).origin;
    const registerDialogHandlers = options.registerDialogHandlers
      || require("./dialog_bridge.cjs").registerDialogHandlers;
    registerDialogHandlers({
      ipcMain: electron.ipcMain,
      dialog,
      getParentWindow: () => mainWindow,
    });
    const registerDownloadHandler = options.registerDownloadHandler
      || require("./download_bridge.cjs").registerDownloadHandler;
    registerDownloadHandler({
      session: session.defaultSession,
      dialog,
      downloadDirectory: app.getPath("downloads"),
      getParentWindow: () => mainWindow,
    });
    session.defaultSession.webRequest.onBeforeSendHeaders(
      { urls: [`${origin}/*`] },
      (details, callback) => addCapabilityHeader(details, callback, origin, backend.launchToken),
    );

    mainWindow = new BrowserWindow({
      width: 1440,
      height: 960,
      minWidth: 1000,
      minHeight: 700,
      show: false,
      autoHideMenuBar: true,
      backgroundColor: "#f4f7fb",
      webPreferences: {
        preload: path.join(__dirname, "preload.cjs"),
        nodeIntegration: false,
        contextIsolation: true,
        sandbox: true,
      },
    });
    installNavigationPolicy(mainWindow, shell, origin);
    mainWindow.on("closed", () => {
      mainWindow = null;
    });
    mainWindow.once("ready-to-show", () => mainWindow?.show());
    await mainWindow.loadURL(`${origin}/`);
    return mainWindow;
  }

  async function shutdownAndExit(exitCode = 0) {
    if (quitting) return;
    quitting = true;
    try {
      await backend?.stop();
    } finally {
      app.exit(exitCode);
    }
  }

  function registerLifecycle() {
    // userData is already set. Never start a second backend for this profile,
    // including a launch that requests the other renderer.
    if (!app.requestSingleInstanceLock()) {
      app.exit(0);
      return;
    }
    app.whenReady().then(start);
    app.on("before-quit", (event) => {
      if (quitting) return;
      event.preventDefault();
      void shutdownAndExit(0);
    });
    app.on("window-all-closed", () => void shutdownAndExit(0));
    app.on("activate", () => {
      if (!mainWindow && !quitting) void start();
    });
  }

  return { registerLifecycle, shutdownAndExit, start };
}

function bootstrap() {
  // Electron is loaded lazily so helper behavior can be tested with plain Node.
  const electron = require("electron");
  const { app, dialog } = electron;
  let storage;
  try {
    storage = resolveStorage({
      launchSwitch: app.commandLine.getSwitchValue("user-data-dir"),
      resourcesPath: app.isPackaged ? process.resourcesPath : null,
      installDirectory: app.isPackaged ? path.dirname(process.execPath) : null,
      roamingAppData: app.getPath("appData"),
      electronDefault: process.platform === "win32" ? null : app.getPath("userData"),
    });
    prepareStorage(storage.root);
  } catch (error) {
    dialog.showErrorBox("Aqua Essence cannot use its data folder", error?.message || "Unknown storage failure");
    app.exit(1);
    return;
  }
  // Set this before Electron is ready so Chromium's cache follows the data.
  app.setPath("userData", storage.root);
  const runtime = createDesktopRuntime(electron, {
    reactRenderer: app.commandLine.hasSwitch("react-renderer"),
    confirmStorage: () => confirmStorage(storage, dialog),
  });
  runtime.registerLifecycle();
}

// Electron >=30 loads the entry file through the ESM translator, so
// `require.main === module` is false when running as the app entry. Detect the
// Electron main process directly; plain-Node test requires still skip bootstrap.
if (require.main === module || (process.versions.electron && process.type === "browser")) bootstrap();

module.exports = {
  addCapabilityHeader,
  createDesktopRuntime,
  installNavigationPolicy,
  isAllowedExternalUrl,
  isSameOrigin,
};
