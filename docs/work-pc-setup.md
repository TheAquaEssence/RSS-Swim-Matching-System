# Work PC setup

For IT and the operator installing Aqua Essence on a managed Windows PC.
The app has one user. Its database is not shared between Windows accounts
or computers, and it needs no server, account or internet connection.

## Agreed setup

Confirmed on 23 December 2026 for the first work PC:

- Install for one user, in that person's own Windows account, with the default
  data folder.
- The workplace allows the unsigned installer and the Jackrabbit Exporter
  extension. The technical controls on that PC still need the checks below.
- Start with an empty database. Do not move data from an earlier setup. If the
  earlier-data notice appears, choose **Start empty**. The earlier folder stays
  as it is.
- No backup arrangement was requested, so the database on that PC is the only
  copy. See [what Jackrabbit cannot restore](#what-jackrabbit-cannot-restore).

The other options in this guide are for later changes or other PCs.

## What goes where

| Item | Location | Notes |
| --- | --- | --- |
| Program, with its matching service | `%LOCALAPPDATA%\Programs\Aqua Essence` for one user, `%ProgramFiles%\Aqua Essence` for all users, or the folder chosen in setup | `Aqua Essence.exe` and `resources\backend\aqua-backend.exe` stay together. The app never writes here. Updating and uninstalling delete this folder with everything in it. |
| Database, settings, imports, edits, jobs, logs, temporary files and browser cache | `%LOCALAPPDATA%\AquaEssence` | Belongs to the signed-in Windows account. Does not roam. Contains personal data. |
| Exports and reports | Chosen in the save window, which opens in Downloads | Choose an approved folder. While you choose, Windows can hold a partial file in Downloads. |
| Source files | Wherever the operator keeps them | Read in place. **Tools → Instructor file** changes the selected instructor file and briefly creates a `.aqua-` copy beside a workbook. |
| Setup copy | `%LOCALAPPDATA%\aqua-essence-desktop-updater` | The installer keeps a copy of itself. It holds no operational data and can be deleted. |

## Use a different data folder

Skip this unless policy requires it. Use a folder on a local drive that only
this Windows account, administrators and backup can read. A new folder at the
top of a drive is often open to every account, so set its permissions first.

```powershell
.\Aqua-Essence-Setup-0.2.0-x64.exe /S /currentuser /DATADIR="D:\AquaData" /D=C:\Apps\Aqua Essence
```

- `/DATADIR` works with or without `/S`. Updates and reinstalls of the same
  type (one user or all users) keep it. Pass it again to change it. An empty
  `/DATADIR=` returns to the default.
- `/D` sets the installation folder. It must come last, without quotes. Give
  it a folder used for nothing else, because uninstalling deletes that folder.
- Setup records the value in `resources\data-directory.txt` and under
  `Software\Aqua Essence` in HKCU, or HKLM for all users. For a copied,
  unpacked build, create that text file with one path, saved as UTF-8.
- Changing the setting does not move data. See [Move existing data](#move-existing-data).

The path must be literal, such as `D:\AquaData`. The app refuses relative
paths, `%VARIABLES%`, whole drives, network paths, the roaming profile,
OneDrive folders it can identify, and any folder overlapping the installation.
It cannot recognize other sync tools or a mapped network drive, so check for
those. An all-users setting gives every Windows account the same folder. Use
it only when one account runs the app.

For one launch, `AQUA_USER_DATA` or `--user-data-dir` overrides the deployed
setting. See [environment variables](development.md#environment-variables).

If the folder cannot be used, the app names it, gives the reason and closes.
It never switches to another folder.

## Checklist

### Before installing

- [ ] Check the installer against the release's `SHA256SUMS`. It is
      [unsigned](decisions.md#release-posture), so SmartScreen or policy can block it.
- [ ] Choose one user, as agreed above. It needs no administrator rights.
      AppLocker's default rules block programs in user-writable folders even
      when the installer is approved. If they apply, IT needs to add a rule. An
      all-users installation needs administrator rights.
- [ ] If AppLocker, App Control or antivirus applies, allow the installer, its
      uninstaller, `Aqua Essence.exe` and `aqua-backend.exe` with the DLLs in both
      folders. Unsigned files need path or hash rules. Hashes change with every
      version. Do not turn protection off to make the app run.
- [ ] Allow connections within the PC on `127.0.0.1`. No inbound firewall rule is needed.
- [ ] Confirm that the disk is encrypted and that the data folder is not
      synchronized, redirected or cleared at sign-out.

### Install and first run

- [ ] Run setup as the operator. Do not start the app as administrator.
- [ ] Open the app from the Start menu. The lower-left corner should read **Host: online**.
- [ ] Confirm that `%LOCALAPPDATA%\AquaEssence\data\aqua_essence.db`, or the
      same file in the deployed folder, now exists.
- [ ] Generate a result with the synthetic demo, save a CSV and a PDF, then
      close and reopen the app. This also runs the separate matching process.
- [ ] If a notice reports earlier data, choose **Start empty** for the agreed
      setup. To keep that data instead, choose **Close** and see
      [Move existing data](#move-existing-data).
- [ ] Import from Jackrabbit, then complete instructor profiles in the app.

### Update

- [ ] Close the app. An update can upgrade the database, and an older app version
      cannot open it afterwards. To be able to go back, first
      [copy the database](database-schema-migrations.md#backups-and-recovery).
- [ ] Run the new installer with the same user type and installation folder.
- [ ] Open the app and check that instructors, history and settings are present.

There is no automatic update. See [rolling back](versioning.md#rolling-back-a-bad-release).

### Uninstall

- [ ] Uninstall from Windows Settings. This removes the program and shortcuts
      and keeps the data folder and any `/DATADIR` setting.
- [ ] Keep or delete the data folder under the organization's
      [retention rules](privacy-and-data-retention.md#deleting-operational-data).
      Exports, original files and backups are separate copies.
- [ ] If the app will not return, also delete the `Software\Aqua Essence`
      registry key and the setup copy.

### Data retention

- [ ] Confirm that the operator knows there is no backup, and what would be lost.
- [ ] Confirm that 30 days for jobs and 14 days for logs suits the organization.
      Imports, edited copies and the database have no automatic limit.
- [ ] Include Downloads, the Recycle Bin and backups when deleting data.

### What Jackrabbit cannot restore

A new import brings back bookings, swimmers and staff identities that are still
in Jackrabbit. It does not bring back work saved only in the app:

- instructor colors, styles and baby, adult and adapted qualifications;
- confirmed swimmer assessments;
- confirmed lesson history and corrections. Archived enrollment links do not
  prove that lessons took place;
- edited rankings and reference tables, settings, imports and past results.

If the PC or data folder is lost, staff must enter these again. If that becomes
unacceptable, agree who keeps a protected copy, where and for how long, then
follow [backups and recovery](database-schema-migrations.md#backups-and-recovery).

### Jackrabbit Exporter extension

The [extension](jackrabbit-exporter.md) is installed separately in the browser.
The app does not install it or talk to it. Version 1.1.0 declares:

- [ ] `storage`, which holds captured records in the browser profile until cleared.
- [ ] Access to `https://*.jackrabbitclass.com/*` and `https://*.jackrabbittech.com/*` only.
- [ ] Check the installed version's list against this one. Stop if it asks for more.
- [ ] Confirm that it installs and runs in the operator's browser. It is approved,
      but browser policy can still block developer mode or unpacked extensions.
- [ ] Confirm that the browser profile does not sync extension data and that
      downloads of the JSON bundle are allowed to an approved folder.

## Move existing data

Versions before this change stored data in `%APPDATA%\aqua-essence-desktop`,
which is part of the roaming profile. The app no longer uses that folder. If it
finds data there, or in the default folder when a different one is deployed, and
the current folder is empty, it asks before starting. It never copies, changes or
deletes the earlier folder.

1. Close Aqua Essence. In Task Manager, check that `aqua-backend.exe` has ended.
2. Make sure the current data folder has no `data` or `settings` folder. If it
   does, stop and decide which copy to keep. Do not merge them.
3. Copy the **whole** earlier folder. Do not copy only the database, since
   settings, edited rankings and imports sit beside it.

   ```powershell
   robocopy "$env:APPDATA\aqua-essence-desktop" "$env:LOCALAPPDATA\AquaEssence" /E /COPY:DAT /XJ
   ```

   A `robocopy` exit code below 8 means the copy succeeded.
4. Open the app and check instructors, history, rankings and the latest result.
   App-managed files selected in settings follow the move.
5. Keep the earlier folder until checked, then delete it under the retention
   rules. It holds the same personal data and may have copies on a profile server.

Do not go back to an earlier app version after moving. It would open the old folder.

## Check the React workspace

Use an isolated synthetic profile. Confirm **Import files** opens with no
special shortcut arguments. Test Windows open and save dialogs, including
cancel and overwrite, then compare the CSV and printed PDF. Restart and
confirm finalized bookings remain read-only in **Tools → Prior results**.
Check keyboard navigation, focus, Narrator or NVDA announcements and forced
colors at 100%, 125%, 150%, 175% and 200% display scaling. Record startup
time and installed size under the managed account.

## If the app does not start

Close every instance before a repair. Reinstall the approved build if its
assets are missing. Retired renderer switches no longer select another UI.
Never reset storage or install an older build against a newer database.
See [cutover recovery](renderer-cutover.md#after-retirement).


| Message | What to do |
| --- | --- |
| **Aqua Essence cannot use its data folder** | Fix the folder, permission or setting it names. Controlled folder access in Windows Security can also block writing. |
| **The local backend process could not be launched** | Windows policy or antivirus probably blocked `aqua-backend.exe`. Check the AppLocker, CodeIntegrity or Defender event log. |
| **The bundled backend executable is missing** | Check the antivirus quarantine, then reinstall. |
| **The local backend did not become ready** | Close every copy of the app and try again. If a box mentions a newer database, see [rolling back](versioning.md#older-versions-and-newer-databases). |

Do not send the database, logs or screenshots with names for support.

## What Windows still manages

The app cannot control copies made by the page file, hibernation, crash dumps,
restore points, search indexing, recent-file lists, antivirus samples, backup
agents or the browser. Shortcuts, the Uninstall entry and Prefetch files are also
written outside the data folder. Apply the organization's device policy to these.
