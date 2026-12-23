Unicode true
SetCompressor /SOLID lzma
!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh
!include WinVer.nsh
Name "Arvox"
OutFile "out/Arvox Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Arvox"
RequestExecutionLevel user
BrandingText "Arvox by Atharv Gupta"
ShowInstDetails nevershow
ShowUninstDetails nevershow
AutoCloseWindow true
VIProductVersion 0.2.0.0
VIAddVersionKey ProductName "Arvox"
VIAddVersionKey CompanyName "Atharv Gupta"
VIAddVersionKey FileDescription "Arvox Setup"
VIAddVersionKey FileVersion "0.2.0"
VIAddVersionKey LegalCopyright "Atharv Gupta"
!define MUI_ICON "logo/arvox.ico"
!define MUI_UNICON "logo/arvox.ico"
!define MUI_BGCOLOR "FCF5EC"
!define MUI_TEXTCOLOR "2F2E2A"
!define MUI_INSTFILESPAGE_COLORS "E16A32 FCF5EC"
!define MUI_INSTFILESPAGE_PROGRESSBAR "colored"
!define MUI_PAGE_HEADER_TEXT "Getting Arvox ready"
!define MUI_PAGE_HEADER_SUBTEXT "This takes a moment. Arvox will open by itself."
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!define UN "Software\Microsoft\Windows\CurrentVersion\Uninstall\Arvox"

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "Arvox needs 64-bit Windows 10 or 11." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Section
  ${If} ${FileExists} "$INSTDIR\Arvox.exe"
    ExecWait '"$INSTDIR\Arvox.exe" --quit'
    Sleep 1500
    RMDir /r "$INSTDIR\app"
    RMDir /r "$INSTDIR\runtime"
  ${EndIf}
  SetOutPath "$INSTDIR"
  ClearErrors
  File /r "stage/*"
  ${If} ${Errors}
    MessageBox MB_OK|MB_ICONEXCLAMATION "Arvox is still open. Right click its pill, choose Quit, then run this setup again." /SD IDOK
    Abort
  ${EndIf}
  File "logo/arvox.ico"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Arvox.lnk" "$INSTDIR\Arvox.exe" "" "$INSTDIR\arvox.ico"
  CreateShortcut "$DESKTOP\Arvox.lnk" "$INSTDIR\Arvox.exe" "" "$INSTDIR\arvox.ico"
  WriteRegStr HKCU "${UN}" DisplayName "Arvox"
  WriteRegStr HKCU "${UN}" DisplayVersion "0.2.0"
  WriteRegStr HKCU "${UN}" Publisher "Atharv Gupta"
  WriteRegStr HKCU "${UN}" DisplayIcon "$INSTDIR\arvox.ico"
  WriteRegStr HKCU "${UN}" InstallLocation "$INSTDIR"
  WriteRegStr HKCU "${UN}" UninstallString '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UN}" NoModify 1
  WriteRegDWORD HKCU "${UN}" NoRepair 1
SectionEnd

Function .onInstSuccess
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\Arvox.exe"'
FunctionEnd

Section Uninstall
  ExecWait '"$INSTDIR\Arvox.exe" --quit'
  Sleep 1500
  MessageBox MB_YESNO|MB_ICONQUESTION "Also delete your settings and saved AI keys?" /SD IDNO IDNO keep
    ExecWait '"$INSTDIR\Arvox.exe" --forget'
    Delete "$LOCALAPPDATA\Arvox\settings.json"
    Delete "$LOCALAPPDATA\Arvox\models.json"
    Delete "$LOCALAPPDATA\Arvox\error.txt"
    RMDir "$LOCALAPPDATA\Arvox"
  keep:
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Arvox"
  DeleteRegKey HKCU "${UN}"
  Delete "$SMPROGRAMS\Arvox.lnk"
  Delete "$DESKTOP\Arvox.lnk"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\licenses"
  Delete "$INSTDIR\Arvox.exe"
  Delete "$INSTDIR\arvox.ico"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
