; Optional data folder for IT deployment:
;   Aqua-Essence-Setup-<version>-x64.exe /S /DATADIR="D:\AquaData"
; The value is kept in its own registry key because updating removes both the
; installation folder and the key electron-builder manages. An empty
; /DATADIR= returns to the per-user default. Uninstalling keeps the value and
; the data, so a reinstall opens the same database.

!define STORAGE_REGISTRY_KEY "Software\${PRODUCT_NAME}"
!define STORAGE_REGISTRY_VALUE "DataDirectory"

!ifndef BUILD_UNINSTALLER
  !macro customInit
    ; Reject a bad path before an existing installation is touched. The app
    ; repeats these checks and tests write access as the signed-in user.
    ${GetParameters} $R0
    ClearErrors
    ${GetOptions} $R0 "/DATADIR=" $R1
    ${IfNot} ${Errors}
    ${AndIf} $R1 != ""
      StrCpy $R2 $R1 2 1
      ${If} $R2 != ":\"
        MessageBox MB_OK|MB_ICONSTOP "/DATADIR must be a full path on this computer, such as D:\AquaData." /SD IDOK
        SetErrorLevel 2
        Quit
      ${EndIf}
    ${EndIf}
    ClearErrors
  !macroend

  !macro customInstall
    ${GetParameters} $R0
    ClearErrors
    ${GetOptions} $R0 "/DATADIR=" $R1
    ${If} ${Errors}
      ReadRegStr $R1 SHELL_CONTEXT "${STORAGE_REGISTRY_KEY}" "${STORAGE_REGISTRY_VALUE}"
    ${ElseIf} $R1 == ""
      DeleteRegValue SHELL_CONTEXT "${STORAGE_REGISTRY_KEY}" "${STORAGE_REGISTRY_VALUE}"
      DeleteRegKey /ifempty SHELL_CONTEXT "${STORAGE_REGISTRY_KEY}"
    ${Else}
      WriteRegStr SHELL_CONTEXT "${STORAGE_REGISTRY_KEY}" "${STORAGE_REGISTRY_VALUE}" "$R1"
    ${EndIf}

    ${If} $R1 != ""
      ClearErrors
      FileOpen $R2 "$INSTDIR\resources\data-directory.txt" w
      FileWriteUTF16LE /BOM $R2 "$R1$\r$\n"
      FileClose $R2
      ${If} ${Errors}
        MessageBox MB_OK|MB_ICONSTOP "The data folder setting could not be saved. Run setup again before using Aqua Essence." /SD IDOK
        SetErrorLevel 2
        Quit
      ${EndIf}
    ${EndIf}
    ClearErrors
  !macroend
!endif
