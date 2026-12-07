Unicode true
!include "MUI2.nsh"
Name "Agent001"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Agent001"
RequestExecutionLevel user
SetCompressor /SOLID zlib
BrandingText "Agent001 ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Agent001"
VIAddVersionKey "FileDescription" "Agent001 Desktop Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Umrzoq Yulchiyev"

!define MUI_ICON "..\src\personal_agent\desktop\a01-app.ico"
!define MUI_UNICON "..\src\personal_agent\desktop\a01-app.ico"
!define MUI_WELCOMEPAGE_TITLE "Agent001’ni o‘rnatish"
!define MUI_WELCOMEPAGE_TEXT "O‘rnatishdan keyin Agent001’ni oching. Ilova ovoz va hisoblarni ulash bo‘yicha yo‘l ko‘rsatadi."
!define MUI_FINISHPAGE_TITLE "Agent001 o‘rnatildi"
!define MUI_FINISHPAGE_TEXT "Agent001’ni oching. Birinchi ishga tushirish uchun internet kerak."
!define MUI_FINISHPAGE_RUN "$INSTDIR\Agent001.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Agent001’ni ochish"
!define MUI_ABORTWARNING

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}\*"
  Delete "$SMPROGRAMS\Yordamchi.lnk"
  Delete "$SMPROGRAMS\A01.lnk"
  Delete "$SMPROGRAMS\AgentOS.lnk"
  CreateShortcut "$SMPROGRAMS\Agent001.lnk" "$INSTDIR\Agent001.exe" "" "$INSTDIR\src\personal_agent\desktop\a01-app.ico"
  System::Call 'shell32::SHChangeNotify(i 0x2000, i 5, w "$INSTDIR\Agent001.exe", p 0)'
  System::Call 'shell32::SHChangeNotify(i 0x2000, i 5, w "$INSTDIR\src\personal_agent\desktop\a01-app.ico", p 0)'
  System::Call 'shell32::SHChangeNotify(i 0x2000, i 5, w "$SMPROGRAMS\Agent001.lnk", p 0)'
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Agent001" "DisplayName" "Agent001"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Agent001" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Agent001" "DisplayIcon" "$INSTDIR\Agent001.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Agent001" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Agent001" "NoModify" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$SMPROGRAMS\Agent001.lnk"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Agent001"
  Delete "$INSTDIR\Dockerfile"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\pyproject.toml"
  Delete "$INSTDIR\uv.lock"
  Delete "$INSTDIR\Agent001.exe"
  RMDir /r "$INSTDIR\src"
  RMDir /r "$INSTDIR\docs"
  RMDir /r "$INSTDIR\scripts"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
