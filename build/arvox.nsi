; Copyright (C) 2026 Atharv Gupta
; SPDX-License-Identifier: GPL-3.0-only
Unicode true
SetCompressor /SOLID lzma
!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh
!include WinVer.nsh
Name "Arvox"
OutFile "work/Arvox-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Arvox"
RequestExecutionLevel user
BrandingText "Arvox ${VERSION} by Atharv Gupta"
ShowInstDetails show
ShowUninstDetails show
AutoCloseWindow true
VIProductVersion ${VERSION}.0
VIAddVersionKey ProductName "Arvox"
VIAddVersionKey CompanyName "Atharv Gupta"
VIAddVersionKey FileDescription "Arvox Setup"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey LegalCopyright "(C) 2026 Atharv Gupta, GPL-3.0"
!define MUI_ICON "../assets/arvox.ico"
!define MUI_UNICON "../assets/arvox.ico"
!define MUI_BGCOLOR "FCF5EC"
!define MUI_TEXTCOLOR "2F2E2A"
!define MUI_INSTFILESPAGE_COLORS "2F2E2A FCF5EC"
!define MUI_INSTFILESPAGE_PROGRESSBAR "colored"
!define MUI_PAGE_HEADER_TEXT "Getting Arvox ${VERSION} ready"
!define MUI_PAGE_HEADER_SUBTEXT "Arvox will open by itself. Your keys and settings stay."
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_HEADER_TEXT "Remove Arvox"
!define MUI_PAGE_HEADER_SUBTEXT "Everything Arvox saved on this PC will be deleted."
!define MUI_UNCONFIRMPAGE_TEXT_TOP "This deletes the app, your settings, your saved AI keys and the shortcuts. It cannot be undone."
!insertmacro MUI_UNPAGE_CONFIRM
!define MUI_PAGE_HEADER_TEXT "Removing Arvox"
!define MUI_PAGE_HEADER_SUBTEXT "Deleting every file from this PC."
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!define UN "Software\Microsoft\Windows\CurrentVersion\Uninstall\Arvox"
!define RUN "Software\Microsoft\Windows\CurrentVersion\Run"

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "Arvox needs 64-bit Windows 10 or 11." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

; Steps stay in the list. File names only pass by above the bar, which keeps setup fast.
!macro Say text
  SetDetailsPrint both
  DetailPrint "${text}"
  SetDetailsPrint textonly
!macroend

; Closes a running Arvox and waits until Windows has really let go of it.
!macro CloseArvox un
Function ${un}CloseArvox
  ${If} ${FileExists} "$INSTDIR\Arvox.exe"
    !insertmacro Say "Closing Arvox"
    ${If} ${FileExists} "$INSTDIR\runtime\python312.dll"      ; a broken Arvox would only show an error box and wait
      ExecWait '"$INSTDIR\Arvox.exe" --quit'
    ${EndIf}
    ${For} $0 1 40
      ClearErrors
      Delete "$INSTDIR\Arvox.exe"
      ${IfNot} ${FileExists} "$INSTDIR\Arvox.exe"
        Return
      ${EndIf}
      Sleep 250
    ${Next}
    MessageBox MB_OK|MB_ICONEXCLAMATION "Arvox is still open. Right click its pill, choose Quit, then try again." /SD IDOK
    Abort "Arvox is still open"
  ${EndIf}
FunctionEnd
!macroend
!insertmacro CloseArvox ""
!insertmacro CloseArvox "un."

; Puts one part of the new version in place. The old part is first moved aside in one step, so nothing is half deleted.
; If another program holds a file, that file is renamed away. If even that fails, the new files are copied over the old ones.
!macro Swap item
  Rename "$INSTDIR\${item}" "$INSTDIR\old\${item}"
  ${If} ${FileExists} "$INSTDIR\${item}\*.*"
    RMDir /r "$INSTDIR\${item}"
    FindFirst $2 $3 "$INSTDIR\${item}\*.*"
    ${DoWhile} $3 != ""
      ${If} $3 != "."
      ${AndIf} $3 != ".."
        Rename "$INSTDIR\${item}\$3" "$INSTDIR\old\$3"
      ${EndIf}
      FindNext $2 $3
    ${Loop}
    FindClose $2
    RMDir "$INSTDIR\${item}"
  ${EndIf}
  Rename "$INSTDIR\new\${item}" "$INSTDIR\${item}"
  ${If} ${FileExists} "$INSTDIR\new\${item}\*.*"
    CopyFiles /SILENT "$INSTDIR\new\${item}\*.*" "$INSTDIR\${item}"
  ${EndIf}
!macroend

Section
  !insertmacro Say "Unpacking Arvox ${VERSION}"
  RMDir /r "$INSTDIR\new"
  SetOutPath "$INSTDIR\new"
  ClearErrors
  ; The new version is unpacked next to the old one first. If this fails, the old one still works.
  File /r "work/stage/*"
  ${If} ${Errors}
    SetOutPath "$TEMP"
    RMDir /r "$INSTDIR\new"
    MessageBox MB_OK|MB_ICONEXCLAMATION "Arvox could not be unpacked. Check your free disk space and try again." /SD IDOK
    Abort "Could not unpack"
  ${EndIf}
  SetOutPath "$TEMP"
  Call CloseArvox
  !insertmacro Say "Deleting the old version"
  RMDir /r "$INSTDIR\old"
  ${If} ${FileExists} "$INSTDIR\old\*.*"            ; still held from an earlier update
    GetTempFileName $4 "$INSTDIR"
    Delete $4
    Rename "$INSTDIR\old" $4
    RMDir /r /REBOOTOK $4
  ${EndIf}
  CreateDirectory "$INSTDIR\old"
  Delete "$INSTDIR\arvox.ico"
  !insertmacro Say "Putting the new version in place"
  !insertmacro Swap "app"
  !insertmacro Swap "runtime"
  !insertmacro Swap "licenses"
  !insertmacro Swap "engine"
  Rename "$INSTDIR\new\arvox.ico" "$INSTDIR\arvox.ico"
  Rename "$INSTDIR\new\Arvox.exe" "$INSTDIR\Arvox.exe"
  ${IfNot} ${FileExists} "$INSTDIR\Arvox.exe"
  ${OrIfNot} ${FileExists} "$INSTDIR\app\arvox.py"
  ${OrIfNot} ${FileExists} "$INSTDIR\runtime\python312.dll"
  ${OrIfNot} ${FileExists} "$INSTDIR\runtime\Lib\os.py"
    MessageBox MB_OK|MB_ICONEXCLAMATION "Arvox could not finish. Restart your PC and run this setup again." /SD IDOK
    Abort "Could not finish"
  ${EndIf}
  RMDir /r "$INSTDIR\new"
  RMDir /r "$INSTDIR\old"                             ; what is still held goes with the next update
  !insertmacro Say "Keeping your keys and settings"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ReadRegStr $1 HKCU "${UN}" DisplayVersion
  CreateShortcut "$SMPROGRAMS\Arvox.lnk" "$INSTDIR\Arvox.exe" "" "$INSTDIR\arvox.ico"
  ${If} $1 == ""                    ; only on a first install, so a deleted desktop icon stays deleted
    CreateShortcut "$DESKTOP\Arvox.lnk" "$INSTDIR\Arvox.exe" "" "$INSTDIR\arvox.ico"
  ${EndIf}
  WriteRegStr HKCU "${UN}" DisplayName "Arvox"
  WriteRegStr HKCU "${UN}" DisplayVersion "${VERSION}"
  WriteRegStr HKCU "${UN}" Publisher "Atharv Gupta"
  WriteRegStr HKCU "${UN}" DisplayIcon "$INSTDIR\arvox.ico"
  WriteRegStr HKCU "${UN}" InstallLocation "$INSTDIR"
  WriteRegStr HKCU "${UN}" UninstallString '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UN}" NoModify 1
  WriteRegDWORD HKCU "${UN}" NoRepair 1
  ${IfNot} ${FileExists} "$LOCALAPPDATA\Arvox\learn-decided"          ; asked until the user has answered once, on an install or an update
  ${AndIfNot} ${FileExists} "$LOCALAPPDATA\Arvox\learn.txt"
  ${AndIfNot} ${Silent}
    CreateDirectory "$LOCALAPPDATA\Arvox"
    MessageBox MB_YESNO|MB_ICONQUESTION "Let Arvox learn your apps, files and downloads?$\r$\n$\r$\nIt only reads: it never opens, moves or deletes anything while it looks, never reads passwords or browser history, and keeps everything on this PC.$\r$\nYou can change this any time in Arvox Preferences." /SD IDNO IDYES learn_yes
    FileOpen $0 "$LOCALAPPDATA\Arvox\learn.txt" w
    FileWrite $0 "no"
    FileClose $0
    Goto learn_done
    learn_yes:
    FileOpen $0 "$LOCALAPPDATA\Arvox\learn.txt" w
    FileWrite $0 "yes"
    FileClose $0
    learn_done:
  ${EndIf}
  !insertmacro Say "Opening Arvox"
SectionEnd

Function .onInstSuccess
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\Arvox.exe"'
FunctionEnd

Section Uninstall
  SetOutPath "$TEMP"
  !insertmacro Say "Closing Arvox"
  ${If} ${FileExists} "$INSTDIR\runtime\python312.dll"
    ExecWait '"$INSTDIR\Arvox.exe" --quit'
    !insertmacro Say "Deleting saved AI keys"
    ExecWait '"$INSTDIR\Arvox.exe" --forget'
  ${EndIf}
  Call un.CloseArvox
  !insertmacro Say "Deleting settings"
  ${If} ${FileExists} "$LOCALAPPDATA\Arvox\memory\*.*"
    MessageBox MB_YESNO|MB_ICONQUESTION "Keep Arvox memory (the list of your apps and files) for a later install?$\r$\nIt stays only on this PC." /SD IDYES IDNO forget_memory
    RMDir /r "$LOCALAPPDATA\Arvox-memory-kept"
    Rename "$LOCALAPPDATA\Arvox\memory" "$LOCALAPPDATA\Arvox-memory-kept"
    RMDir /r "$LOCALAPPDATA\Arvox"
    CreateDirectory "$LOCALAPPDATA\Arvox"
    Rename "$LOCALAPPDATA\Arvox-memory-kept" "$LOCALAPPDATA\Arvox\memory"
    Goto memory_done
  forget_memory:
  ${EndIf}
  RMDir /r "$LOCALAPPDATA\Arvox"
  memory_done:
  !insertmacro Say "Deleting shortcuts"
  DeleteRegValue HKCU "${RUN}" "Arvox"
  Delete "$SMPROGRAMS\Arvox.lnk"
  Delete "$DESKTOP\Arvox.lnk"
  !insertmacro Say "Deleting the app"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\licenses"
  RMDir /r "$INSTDIR\engine"
  RMDir /r "$INSTDIR\new"
  RMDir /r "$INSTDIR\old"
  Delete "$INSTDIR\arvox.ico"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UN}"
  ${If} ${FileExists} "$INSTDIR\*.*"
    MessageBox MB_OK|MB_ICONEXCLAMATION "Some files are in use. Restart your PC, then delete this folder:$\n$INSTDIR" /SD IDOK
  ${Else}
    MessageBox MB_OK|MB_ICONINFORMATION "Arvox and everything it saved are gone from this PC." /SD IDOK
  ${EndIf}
SectionEnd
