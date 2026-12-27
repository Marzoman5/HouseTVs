@echo off
rem Runs idf.py on firmware\ with ESP-IDF 6.1. Usage: tools\idf.cmd <build-name> <idf.py args...>
rem Example: tools\idf.cmd body build
rem The build folder is kept short and outside the repo because Windows paths get too long.
setlocal
if not defined IDF_TOOLS_PATH set "IDF_TOOLS_PATH=C:\Espressif"
if not defined STACKCHAN_IDF set "STACKCHAN_IDF=C:\esp\esp-idf-v6.1"
if not defined STACKCHAN_BUILD set "STACKCHAN_BUILD=C:\esp\build"
rem Not under AppData: Git fails in the private copy that packaged apps get there.
if not defined IDF_COMPONENT_CACHE_PATH set "IDF_COMPONENT_CACHE_PATH=%IDF_TOOLS_PATH%\component-cache"
rem Keep Unix line endings in fetched components, or their checksums fail. This build only.
set GIT_CONFIG_COUNT=1
set GIT_CONFIG_KEY_0=core.autocrlf
set GIT_CONFIG_VALUE_0=false
set PYTHONUTF8=1
set IDF_CCACHE_ENABLE=1
rem Taken before "shift", which also moves %%0.
set "FW=%~dp0..\firmware"
set "NAME=%~1"
if "%NAME%"=="" (echo Usage: tools\idf.cmd ^<build-name^> ^<idf.py args^> & exit /b 2)
rem Flashing is refused here: "idf.py flash" also rewrites the bootloader, partition table and slot
rem data. tools\flash.py is the only way to put firmware on the robot.
echo %* | findstr /i "flash erase otadata dfu" >nul && (echo Refused: use tools\flash.py to flash the robot. & exit /b 3)
set "ARGS="
:collect
shift
if not "%~1"=="" (set "ARGS=%ARGS% %1" & goto collect)
call "%STACKCHAN_IDF%\export.bat" >nul
if errorlevel 1 (echo ESP-IDF setup failed. Run "%STACKCHAN_IDF%\export.bat" to see why. & exit /b 1)
cd /d "%FW%" || exit /b 1
idf.py -B "%STACKCHAN_BUILD%\%NAME%" -DSDKCONFIG="%STACKCHAN_BUILD%\%NAME%\sdkconfig" %ARGS%
exit /b %ERRORLEVEL%
