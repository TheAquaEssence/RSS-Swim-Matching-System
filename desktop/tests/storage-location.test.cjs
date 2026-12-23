"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const {
  DEPLOYMENT_FILE,
  StorageError,
  confirmStorage,
  findUnusedData,
  prepareStorage,
  resolveStorage,
} = require("../storage-location.cjs");

const LOCAL = "C:\\Users\\Pool\\AppData\\Local";
const ROAMING = "C:\\Users\\Pool\\AppData\\Roaming";
const RESOURCES = "C:\\Apps\\Aqua Essence\\resources";

// Windows path rules can be checked on any host because nothing is on disk.
function windows({ environment = {}, deployed, links = {}, ...options } = {}) {
  const missing = () => Object.assign(new Error("missing"), { code: "ENOENT" });
  return resolveStorage({
    platform: "win32",
    environment: { LOCALAPPDATA: LOCAL, APPDATA: ROAMING, ...environment },
    roamingAppData: ROAMING,
    resourcesPath: RESOURCES,
    installDirectory: "C:\\Apps\\Aqua Essence",
    fs: {
      readFileSync(file) {
        assert.equal(file, path.win32.join(RESOURCES, DEPLOYMENT_FILE));
        if (deployed === undefined) throw missing();
        if (deployed instanceof Error) throw deployed;
        return Buffer.isBuffer(deployed) ? deployed : Buffer.from(deployed);
      },
      realpathSync: { native(target) { if (links[target]) return links[target]; throw missing(); } },
    },
    ...options,
  });
}

function scratch(t) {
  const directory = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), "aqua-storage-")));
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  return directory;
}

test("Windows defaults to the current account's local application data", () => {
  const storage = windows();
  assert.equal(storage.root, `${LOCAL}\\AquaEssence`);
  assert.equal(storage.source, "default");
  assert.deepEqual(storage.previous, [`${ROAMING}\\aqua-essence-desktop`]);
  assert.throws(() => windows({ environment: { LOCALAPPDATA: "" } }), StorageError);
  assert.throws(() => windows({ environment: { LOCALAPPDATA: "relative" } }), StorageError);
});

test("launch overrides win over deployment, and deployment wins over the default", () => {
  const launch = windows({
    environment: { AQUA_USER_DATA: "  D:\\Launch  " }, launchSwitch: "D:\\Switch", deployed: "D:\\Deployed",
  });
  assert.deepEqual(launch, { root: "D:\\Launch", source: "launch", previous: [] });
  assert.equal(windows({ launchSwitch: "D:\\Switch", deployed: "D:\\Deployed" }).root, "D:\\Switch");
  assert.equal(windows({ environment: { AQUA_USER_DATA: "  " }, deployed: "D:\\Deployed" }).root, "D:\\Deployed");
  assert.deepEqual(windows({ deployed: "D:\\Deployed" }).previous, [
    `${ROAMING}\\aqua-essence-desktop`, `${LOCAL}\\AquaEssence`,
  ]);
});

test("malformed locations stop startup instead of using another folder", () => {
  for (const value of ["relative\\dir", "D:", "D:\\", "\\"]) {
    assert.throws(() => windows({ environment: { AQUA_USER_DATA: value } }), StorageError, value);
  }
  for (const value of [
    "", "  \r\n", "relative", "D:\\", "\\AquaData", "\\\\server\\share\\Aqua", "\\\\?\\D:\\Aqua",
    "%LOCALAPPDATA%\\Aqua", "D:\\%USERNAME%", "D:\\One\r\nD:\\Two", Buffer.from([0x44, 0x3a, 0x5c, 0xe9]),
    Object.assign(new Error("denied"), { code: "EACCES" }),
  ]) {
    assert.throws(() => windows({ deployed: value }), StorageError, String(value));
  }
});

test("deployment reads UTF-8 and the installer's UTF-16", () => {
  const folder = "D:\\Données Aqua";
  const utf16 = Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from(`${folder}\r\n`, "utf16le")]);
  assert.equal(windows({ deployed: utf16 }).root, folder);
  assert.equal(windows({ deployed: `\uFEFF${folder}\n` }).root, folder);
});

test("deployment rejects roaming, OneDrive and linked locations", () => {
  const onedrive = "C:\\Users\\Pool\\OneDrive - Pool";
  assert.throws(() => windows({ deployed: `${ROAMING.toUpperCase()}\\Aqua` }), /roaming profile/);
  assert.throws(
    () => windows({ environment: { OneDriveCommercial: onedrive }, deployed: `${onedrive}\\Aqua` }), /OneDrive/,
  );
  assert.throws(() => windows({
    environment: { OneDrive: onedrive }, deployed: "D:\\Link\\Aqua", links: { "D:\\Link": onedrive },
  }), /OneDrive/);
  assert.equal(windows({
    environment: { OneDrive: onedrive }, deployed: "C:\\Users\\Pool\\OneDrive - Pool Data",
  }).root, "C:\\Users\\Pool\\OneDrive - Pool Data");
});

test("data and installation folders cannot contain each other", () => {
  for (const folder of ["C:\\Apps\\Aqua Essence", "c:\\apps\\aqua essence\\data", "C:\\Apps"]) {
    assert.throws(() => windows({ deployed: folder }), /must be separate/);
    assert.throws(() => windows({ environment: { AQUA_USER_DATA: folder } }), /must be separate/);
  }
  assert.equal(windows({ deployed: "C:\\Apps\\Aqua Essence Data" }).root, "C:\\Apps\\Aqua Essence Data");
});

test("other platforms keep Electron's default", () => {
  const storage = resolveStorage({ platform: "linux", environment: {}, electronDefault: "/home/dev/.config/aqua" });
  assert.deepEqual(storage, { root: "/home/dev/.config/aqua", source: "default", previous: [] });
});

test("preparing storage leaves no probe and does not change existing data", (t) => {
  const root = path.join(scratch(t), "new", "data root");
  prepareStorage(root);
  assert.deepEqual(fs.readdirSync(root), ["temp"]);
  fs.mkdirSync(path.join(root, "data"));
  const database = path.join(root, "data", "aqua_essence.db");
  fs.writeFileSync(database, "synthetic");
  prepareStorage(root);
  assert.equal(fs.readFileSync(database, "utf8"), "synthetic");
  assert.deepEqual(fs.readdirSync(path.join(root, "data")), ["aqua_essence.db"]);
});

test("blocked storage reports the folder and reason", (t) => {
  const parent = scratch(t);
  const file = path.join(parent, "file");
  fs.writeFileSync(file, "");
  for (const root of [file, path.join(file, "child")]) {
    assert.throws(() => prepareStorage(root), (error) => error instanceof StorageError
      && error.message.includes(root) && error.message.includes("in the way"));
  }
  for (const [code, reason] of [["EPERM", "denied"], ["ENOSPC", "full"], ["ENOENT", "not available"]]) {
    const denied = { ...fs, writeFileSync() { throw Object.assign(new Error(code), { code }); } };
    assert.throws(() => prepareStorage(path.join(parent, code), { fs: denied }), (error) =>
      error.message.includes(reason) && error.message.includes("no other folder was used"));
  }
});

test("a database that cannot be written stops startup", (t) => {
  const root = scratch(t);
  fs.mkdirSync(path.join(root, "data"));
  const database = path.join(root, "data", "aqua_essence.db");
  fs.writeFileSync(database, "synthetic");
  const readOnly = {
    ...fs,
    openSync(file, flags) {
      if (file === database) throw Object.assign(new Error("denied"), { code: "EPERM" });
      return fs.openSync(file, flags);
    },
  };
  assert.throws(() => prepareStorage(root, { fs: readOnly }), (error) => error.message.includes(database));
});

test("earlier data is reported once and never copied or changed", async (t) => {
  const parent = scratch(t);
  const root = path.join(parent, "local");
  const old = path.join(parent, "roaming");
  const storage = { root, source: "default", previous: [old] };
  const dialogs = [];
  const dialog = (response) => ({ async showMessageBox(options) { dialogs.push(options); return { response }; } });

  fs.mkdirSync(path.join(old, "Cache"), { recursive: true });
  assert.equal(await confirmStorage(storage, dialog(0)), true);
  assert.equal(dialogs.length, 0);

  fs.mkdirSync(path.join(old, "data"));
  fs.writeFileSync(path.join(old, "data", "aqua_essence.db"), "synthetic");
  assert.equal(await confirmStorage(storage, dialog(0)), false);
  assert.equal(await confirmStorage(storage, dialog(1)), true);
  assert.equal(dialogs[0].defaultId, 0);
  assert.equal(dialogs[0].cancelId, 0);
  assert.ok(dialogs[0].detail.includes(old) && dialogs[0].detail.includes(root));
  assert.equal(fs.existsSync(root), false);
  assert.equal(fs.readFileSync(path.join(old, "data", "aqua_essence.db"), "utf8"), "synthetic");

  fs.mkdirSync(path.join(root, "settings"), { recursive: true });
  fs.writeFileSync(path.join(root, "settings", "user_settings.json"), "{}");
  assert.equal(await confirmStorage(storage, dialog(0)), true);
  assert.equal(dialogs.length, 2);
});

test("an earlier folder that cannot be read counts as data", () => {
  const storage = { root: "/new", previous: ["/old"] };
  const lstatSync = (file) => {
    throw Object.assign(new Error("x"), { code: file.startsWith("/old") ? "EACCES" : "ENOENT" });
  };
  assert.equal(findUnusedData(storage, { fs: { lstatSync }, platform: "linux" }), "/old");
});
