Unicode true
!include "MUI2.nsh"
!define NOMBRE "Divisigence"
!define ANTIGUO "Separador de guitarras" ; nombre hasta la versión 2.0.0
; CLAVE, InstallDir y la carpeta de datos conservan el nombre antiguo para actualizar sin duplicar ni perder nada
!define CLAVE "Software\Microsoft\Windows\CurrentVersion\Uninstall\SeparadorDeGuitarras"
Name "${NOMBRE}"
OutFile "${SALIDA}"
InstallDir "$LOCALAPPDATA\Programs\SeparadorDeGuitarras"
RequestExecutionLevel user
SetCompressor /SOLID lzma
!define MUI_ICON "..\app\icono.ico"
!define MUI_UNICON "..\app\icono.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${NOMBRE}.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Abrir ${NOMBRE}"
!define MUI_FINISHPAGE_TEXT "La primera vez que la abras descargará PyTorch (entre 0,2 y 3 GB, según tu tarjeta gráfica) y los modelos."
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

; Con la aplicación abierta, Windows no deja borrar sus archivos y todo queda a medias
!macro ESPERAR_CIERRE
otra_vez:
  System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "Local\SeparadorDeGuitarras") p .r0' ; el mismo que en app.py
  FindWindow $1 "DivisigencePreparar" ; la misma clase que en lanzador.c
  StrCmp "$0,$1" "0,0" cerrada
  StrCmp $0 0 +2
  System::Call 'kernel32::CloseHandle(p r0)'
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "La aplicación está abierta. Ciérrala y pulsa Reintentar." /SD IDCANCEL IDRETRY otra_vez
  Abort
cerrada:
!macroend
Function .onInit
  !insertmacro ESPERAR_CIERRE
FunctionEnd
Function un.onInit
  !insertmacro ESPERAR_CIERRE
FunctionEnd

Section
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\${ANTIGUO}.exe"
  Delete "$SMPROGRAMS\${ANTIGUO}.lnk"
  Delete "$DESKTOP\${ANTIGUO}.lnk"
  File /r "${ORIGEN}\*.*"
  CreateShortCut "$SMPROGRAMS\${NOMBRE}.lnk" "$INSTDIR\${NOMBRE}.exe"
  CreateShortCut "$DESKTOP\${NOMBRE}.lnk" "$INSTDIR\${NOMBRE}.exe"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  WriteRegStr HKCU "${CLAVE}" "DisplayName" "${NOMBRE}"
  WriteRegStr HKCU "${CLAVE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLAVE}" "DisplayIcon" "$INSTDIR\${NOMBRE}.exe"
  WriteRegStr HKCU "${CLAVE}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegDWORD HKCU "${CLAVE}" "NoModify" 1
  WriteRegDWORD HKCU "${CLAVE}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  StrCpy $0 "$LOCALAPPDATA\SeparadorGuitarras"
  RMDir /r "$0\env"
  RMDir /r "$0\python"
  RMDir /r "$0\uv"
  RMDir /r "$0\cache"
  RMDir /r "$0\apartado"
  Delete "$0\*.txt"
  Delete "$0\preferencias.*"
  IfFileExists "$0\modelos\*.*" 0 sin_modelos
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "¿Borrar también los modelos descargados? Ocupan entre 1 y 2 GB. Si piensas volver a instalar la aplicación, responde No y no tendrás que descargarlos otra vez." /SD IDNO IDNO sin_modelos
  RMDir /r "$0\modelos"
sin_modelos:
  RMDir "$0\modelos"
  IfFileExists "$0\canciones\*.*" 0 sin_canciones
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "¿Borrar también las canciones que has separado?" /SD IDNO IDNO sin_canciones
  RMDir /r "$0\canciones"
sin_canciones:
  RMDir "$0\canciones"
  RMDir "$0"
  Delete "$SMPROGRAMS\${NOMBRE}.lnk"
  Delete "$DESKTOP\${NOMBRE}.lnk"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\*.exe"
  Delete "$INSTDIR\*.txt"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${CLAVE}"
SectionEnd
