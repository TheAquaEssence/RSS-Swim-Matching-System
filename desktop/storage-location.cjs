"use strict";

// Chooses the one folder that holds the database, settings, jobs, logs and
// Electron profile. A configured location that cannot be used stops startup.
// It never falls back to a different folder.

const crypto = require("node:crypto");
const defaultFs = require("node:fs");
const path = require("node:path");

const DATA_FOLDER = "AquaEssence";
const LEGACY_FOLDER = "aqua-essence-desktop";
const DEPLOYMENT_FILE = "data-directory.txt";
const DATABASE = ["data", "aqua_essence.db"];
const SETTINGS = ["settings", "user_settings.json"];
const MANAGED_FOLDERS = ["data", "settings", "jobs", "logs", "resources", "temp"];
const CLOUD_VARIABLES = ["OneDrive", "OneDriveCommercial", "OneDriveConsumer"];

class StorageError extends Error {
  constructor(message) {
    super(message);
    this.name = "StorageError";
  }
}

function pathFor(platform) {
  return platform === "win32" ? path.win32 : path.posix;
}

// Resolve links and short names in the part that exists, so a junction cannot
// hide where a folder really is.
function canonical(target, { fs, paths }) {
  let existing = paths.resolve(target);
  const missing = [];
  for (;;) {
    try {
      return paths.join(fs.realpathSync.native(existing), ...missing);
    } catch {
      const parent = paths.dirname(existing);
      if (parent === existing) return paths.resolve(target);
      missing.unshift(paths.basename(existing));
      existing = parent;
    }
  }
}

function isInside(child, parent, context) {
  const { paths } = context;
  const relative = paths.relative(canonical(parent, context), canonical(child, context));
  return relative === ""
    || (relative !== ".." && !relative.startsWith(`..${paths.sep}`) && !paths.isAbsolute(relative));
}

function requireAbsolute(value, source, paths) {
  if (!paths.isAbsolute(value)) {
    throw new StorageError(`${source} must be a full path, such as D:\\AquaData. It is set to:\n${value}`);
  }
  const resolved = paths.resolve(value);
  if (resolved === paths.parse(resolved).root) {
    throw new StorageError(`${source} must name a folder, not a whole drive. It is set to:\n${value}`);
  }
  return resolved;
}

function readDeploymentSetting(file, fs) {
  let bytes;
  try {
    bytes = fs.readFileSync(file);
  } catch (error) {
    if (error?.code === "ENOENT") return null;
    throw new StorageError(`The deployed storage setting could not be read (${error?.code || "unknown error"}):\n${file}`);
  }
  // The installer writes UTF-16 with a byte-order mark. Hand-made files are UTF-8.
  const text = bytes[0] === 0xff && bytes[1] === 0xfe
    ? bytes.subarray(2).toString("utf16le")
    : bytes.toString("utf8").replace(/^\uFEFF/, "");
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  if (lines.length !== 1 || /[\uFFFD\0]/.test(lines[0])) {
    throw new StorageError(`The deployed storage setting must contain one folder path, saved as UTF-8:\n${file}`);
  }
  return lines[0];
}

function requireLocalFolder(value, file, environment, context) {
  const { paths, platform } = context;
  const source = `The deployed storage setting (${file})`;
  if (value.includes("%")) {
    throw new StorageError(`${source} must be a literal path. Variables such as %LOCALAPPDATA% are not expanded:\n${value}`);
  }
  const resolved = requireAbsolute(value, source, paths);
  if (platform === "win32" && !/^[a-z]:[\\/]/i.test(value)) {
    throw new StorageError(`${source} must be on a drive of this computer, such as D:\\AquaData. Network paths are not supported:\n${value}`);
  }
  if (environment.APPDATA && isInside(resolved, environment.APPDATA, context)) {
    throw new StorageError(`${source} is inside the roaming profile, which can be copied to other computers:\n${value}`);
  }
  for (const name of CLOUD_VARIABLES) {
    if (environment[name] && isInside(resolved, environment[name], context)) {
      throw new StorageError(`${source} is inside a OneDrive folder. Choose a folder that is not synchronized:\n${value}`);
    }
  }
  return resolved;
}

/**
 * Order: AQUA_USER_DATA, Chromium's --user-data-dir, the deployed setting,
 * then %LOCALAPPDATA%\AquaEssence. Other platforms, used only for development,
 * keep Electron's own default.
 */
function resolveStorage({
  environment = process.env,
  platform = process.platform,
  launchSwitch = "",
  resourcesPath = null,
  installDirectory = null,
  roamingAppData = null,
  electronDefault = null,
  fs = defaultFs,
} = {}) {
  const paths = pathFor(platform);
  const context = { fs, paths, platform };
  const localDefault = platform === "win32" && environment.LOCALAPPDATA?.trim()
    && paths.isAbsolute(environment.LOCALAPPDATA.trim())
    ? paths.join(environment.LOCALAPPDATA.trim(), DATA_FOLDER)
    : null;
  const launchValue = environment.AQUA_USER_DATA?.trim();
  const switchValue = launchSwitch?.trim();
  const deploymentFile = resourcesPath ? paths.join(resourcesPath, DEPLOYMENT_FILE) : null;

  let root;
  let source;
  if (launchValue) {
    root = requireAbsolute(launchValue, "AQUA_USER_DATA", paths);
    source = "launch";
  } else if (switchValue) {
    root = requireAbsolute(switchValue, "--user-data-dir", paths);
    source = "launch";
  } else {
    const deployed = deploymentFile ? readDeploymentSetting(deploymentFile, fs) : null;
    if (deployed !== null) {
      root = requireLocalFolder(deployed, deploymentFile, environment, context);
      source = "deployment";
    } else if (platform !== "win32") {
      root = electronDefault;
      source = "default";
    } else if (localDefault) {
      root = localDefault;
      source = "default";
    } else {
      throw new StorageError("Windows did not provide a local application data folder (LOCALAPPDATA) for this account.");
    }
  }

  // Updating and uninstalling delete the installation folder with its contents.
  if (installDirectory
    && (isInside(root, installDirectory, context) || isInside(installDirectory, root, context))) {
    throw new StorageError(`The data folder and the installation folder must be separate. Updating the app deletes the installation folder.\nData: ${root}\nInstallation: ${installDirectory}`);
  }

  const previous = source === "launch" || platform !== "win32" ? [] : [
    roamingAppData && paths.join(roamingAppData, LEGACY_FOLDER),
    localDefault,
  ].filter((folder) => folder && paths.relative(folder, root) !== "");
  return { root, source, previous };
}

function describeFailure(error) {
  if (["EACCES", "EPERM", "EROFS"].includes(error?.code)) return "Windows denied write access.";
  if (error?.code === "ENOSPC") return "The drive is full.";
  if (error?.code === "EBUSY") return "Another program is using it.";
  if (error?.code === "ENOENT") return "The drive or folder is not available.";
  if (["EEXIST", "ENOTDIR"].includes(error?.code)) return "A file is in the way of a folder.";
  return `The check failed with ${error?.code || "an unknown error"}.`;
}

/** Prove that the folder and existing data can be written before any process uses them. */
function prepareStorage(root, { fs = defaultFs, platform = process.platform } = {}) {
  const paths = pathFor(platform);
  let current = root;
  try {
    fs.mkdirSync(root, { recursive: true });
    fs.mkdirSync(paths.join(root, "temp"), { recursive: true });
    for (const folder of ["", ...MANAGED_FOLDERS]) {
      current = paths.join(root, folder);
      if (!fs.existsSync(current)) continue;
      const probe = paths.join(current, `.aqua-write-check-${crypto.randomUUID()}`);
      fs.writeFileSync(probe, "", { flag: "wx" });
      fs.unlinkSync(probe);
    }
    for (const file of [DATABASE, SETTINGS]) {
      current = paths.join(root, ...file);
      if (fs.existsSync(current)) fs.closeSync(fs.openSync(current, "r+"));
    }
  } catch (error) {
    throw new StorageError(
      `Aqua Essence cannot save data here:\n${current}\n\n${describeFailure(error)} `
      + "Ask IT to give this Windows account permission to change files in this folder, or to set a different data folder. "
      + "Existing data was not changed and no other folder was used.",
    );
  }
}

// Anything other than "not there" counts as data, so an unreadable earlier
// folder is reported instead of being treated as empty.
function hasStoredData(folder, { fs = defaultFs, platform = process.platform } = {}) {
  return [DATABASE, SETTINGS].some((file) => {
    try {
      fs.lstatSync(pathFor(platform).join(folder, ...file));
      return true;
    } catch (error) {
      return !["ENOENT", "ENOTDIR"].includes(error?.code);
    }
  });
}

/** Return an earlier data folder that this empty location would otherwise hide. */
function findUnusedData(storage, options) {
  if (storage.previous.length === 0 || hasStoredData(storage.root, options)) return null;
  return storage.previous.find((folder) => hasStoredData(folder, options)) || null;
}

/** Ask before starting empty. Neither answer copies, moves or deletes anything. */
async function confirmStorage(storage, dialog, options) {
  const found = findUnusedData(storage, options);
  if (!found) return true;
  const { response } = await dialog.showMessageBox({
    type: "warning",
    title: "Earlier Aqua Essence data found",
    message: "Aqua Essence data from an earlier setup is in a different folder.",
    detail: `Earlier data: ${found}\nCurrent data folder: ${storage.root}\n\n`
      + "To keep your instructors, history and settings, close the app and ask IT to follow the "
      + "\"Move existing data\" steps in the work PC guide.\n\n"
      + "Starting empty leaves the earlier folder unchanged, but its data will not appear in the app.",
    buttons: ["Close", "Start empty"],
    defaultId: 0,
    cancelId: 0,
    noLink: true,
  });
  return response === 1;
}

module.exports = {
  DEPLOYMENT_FILE,
  StorageError,
  confirmStorage,
  findUnusedData,
  prepareStorage,
  resolveStorage,
};
