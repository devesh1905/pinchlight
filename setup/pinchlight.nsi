; The setup program of Pinchlight. For one person, without administrator rights. Made by build.py.
Unicode true
ManifestDPIAware true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
Name "Pinchlight"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\Pinchlight"
RequestExecutionLevel user
BrandingText " "
VIProductVersion "${VERSION}.0"
VIAddVersionKey ProductName "Pinchlight"
VIAddVersionKey FileDescription "Pinchlight Setup"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey ProductVersion "${VERSION}"
VIAddVersionKey LegalCopyright "MIT licence"
!include MUI2.nsh
!include LogicLib.nsh
!include nsDialogs.nsh
!include x64.nsh
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Pinchlight"
!define MUI_ICON "${WORK}\pinchlight.ico"
!define MUI_UNICON "${WORK}\pinchlight.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${WORK}\side-96.bmp"
!define MUI_WELCOMEPAGE_TITLE "Install Pinchlight"
!define MUI_WELCOMEPAGE_TEXT "Control Windows with one hand and your webcam.$\r$\n$\r$\nEverything it needs comes along, and it runs only on this PC. The camera stays off until you press play.$\r$\n$\r$\nPress Install to begin."
!define MUI_FINISHPAGE_TITLE "Pinchlight is ready"
!define MUI_FINISHPAGE_TEXT "A small bar appears at the top of your screen. Rest the mouse on it, press play, and hold up a hand.$\r$\n$\r$\nYou find Pinchlight in the Start menu."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Start Pinchlight now"
!define MUI_FINISHPAGE_RUN_FUNCTION Start
!define MUI_PAGE_CUSTOMFUNCTION_SHOW SideWelcome
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_SHOW SideFinish
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; The logo in the size of this screen, in the middle of the side and not stretched.
Var logo
!macro SIDE control
  InitPluginsDir
  System::Call "user32::GetDpiForSystem()i.r0"
  SetOutPath $PLUGINSDIR
  ${If} $0 >= 180
    File /oname=logo.bmp "${WORK}\side-192.bmp"
  ${ElseIf} $0 >= 132
    File /oname=logo.bmp "${WORK}\side-144.bmp"
  ${ElseIf} $0 >= 108
    File /oname=logo.bmp "${WORK}\side-120.bmp"
  ${Else}
    File /oname=logo.bmp "${WORK}\side-96.bmp"
  ${EndIf}
  SetOutPath $TEMP
  ${NSD_AddStyle} ${control} 0x200
  ${NSD_SetBitmap} ${control} "$PLUGINSDIR\logo.bmp" $logo
!macroend
Function SideWelcome
  !insertmacro SIDE $mui.WelcomePage.Image
FunctionEnd
Function SideFinish
  !insertmacro SIDE $mui.FinishPage.Image
FunctionEnd

Function Start
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\Pinchlight.exe" -m pinchlight'
FunctionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Pinchlight needs 64-bit Windows 10 or 11." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

; A running Pinchlight is asked to leave, so that its camera goes off properly.
!macro LEAVE
  ${If} ${FileExists} "$INSTDIR\Pinchlight.exe"
    ExecWait '"$INSTDIR\Pinchlight.exe" -m pinchlight quit' $0
    ${If} $0 != 0
      MessageBox MB_ICONEXCLAMATION "Pinchlight is still running. Close it from its bar, then try again." /SD IDOK
      Abort
    ${EndIf}
  ${EndIf}
!macroend

; Only what this setup brought is removed, never the whole folder whatever is in it.
!macro CLEAN
  RMDir /r "$INSTDIR\Lib"
  RMDir /r "$INSTDIR\DLLs"
  RMDir /r "$INSTDIR\tcl"
  RMDir /r "$INSTDIR\licences"
!macroend

Section
  !insertmacro LEAVE
  !insertmacro CLEAN
  SetOutPath "$INSTDIR"
  File /r "${WORK}\Pinchlight\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortCut "$SMPROGRAMS\Pinchlight.lnk" "$INSTDIR\Pinchlight.exe" "-m pinchlight" "$INSTDIR\pinchlight.ico" 0 SW_SHOWNORMAL "" "Control Windows with one hand"
  WriteRegStr HKCU "${KEY}" "DisplayName" "Pinchlight"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\pinchlight.ico"
  WriteRegStr HKCU "${KEY}" "Publisher" "devesh1905"
  WriteRegStr HKCU "${KEY}" "URLInfoAbout" "https://devesh1905.github.io/pinchlight/"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "EstimatedSize" ${SIZE}
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd

Section Uninstall
  !insertmacro LEAVE
  !insertmacro CLEAN
  Delete "$INSTDIR\Pinchlight.exe"
  Delete "$INSTDIR\python313.dll"
  Delete "$INSTDIR\python3.dll"
  Delete "$INSTDIR\python313._pth"
  Delete "$INSTDIR\vcruntime140.dll"
  Delete "$INSTDIR\vcruntime140_1.dll"
  Delete "$INSTDIR\pinchlight.ico"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Pinchlight.lnk"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
