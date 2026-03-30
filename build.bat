@echo off
chcp 65001 >nul
title JOTA Build — Gerando instalador...

echo.
echo ╔══════════════════════════════════════════════════╗
echo ║   JOTA Disparo WhatsApp — Build do Instalador    ║
echo ║   JW Tecnologia                                  ║
echo ╚══════════════════════════════════════════════════╝
echo.

:: ─── Verificações ────────────────────────────────────────────────
echo [1/6] Verificando dependencias...

where python >nul 2>&1
if errorlevel 1 (
    echo ERRO: Python nao encontrado. Instale em https://python.org
    pause & exit /b 1
)

where pyinstaller >nul 2>&1
if errorlevel 1 (
    echo Instalando PyInstaller...
    pip install pyinstaller -q
)

pip install -r requirements.txt -q
echo       Python OK

:: Verifica Inno Setup
set INNO_PATH=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set INNO_PATH=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe"      set INNO_PATH=%ProgramFiles%\Inno Setup 6\ISCC.exe
if "%INNO_PATH%"=="" (
    echo.
    echo ATENCAO: Inno Setup 6 nao encontrado.
    echo Baixe em https://jrsoftware.org/isdl.php e instale antes de continuar.
    echo O .exe PyInstaller sera gerado em dist\, mas o instalador nao sera criado.
    echo.
    pause
)

:: ─── Node.js portátil ────────────────────────────────────────────
echo [2/6] Verificando Node.js portatil...
if not exist "node\node.exe" (
    echo       Baixando Node.js portatil ^(~30MB^)...
    mkdir node 2>nul
    powershell -NoProfile -Command ^
        "$url='https://nodejs.org/dist/v20.11.1/node-v20.11.1-win-x64.zip';" ^
        "$zip='node\node.zip';" ^
        "Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing;" ^
        "Expand-Archive -Path $zip -DestinationPath 'node_tmp' -Force;" ^
        "Copy-Item 'node_tmp\node-v20.11.1-win-x64\node.exe' 'node\node.exe';" ^
        "Remove-Item 'node_tmp' -Recurse -Force;" ^
        "Remove-Item $zip -Force"
    if not exist "node\node.exe" (
        echo ERRO: Falha ao baixar Node.js. Coloque node.exe manualmente em node\node.exe
        pause & exit /b 1
    )
    echo       Node.js baixado com sucesso.
) else (
    echo       node\node.exe ja existe — pulando download.
)

:: ─── Ícone ────────────────────────────────────────────────────────
echo [3/6] Verificando icone...
if not exist "icon.ico" (
    echo ERRO: icon.ico nao encontrado. Gere o icone antes de compilar.
    pause & exit /b 1
)
echo       icon.ico OK

:: ─── PyInstaller ─────────────────────────────────────────────────
echo [4/6] Compilando Python com PyInstaller...
if exist "dist\JOTA Disparo" rmdir /s /q "dist\JOTA Disparo"
if exist "build"              rmdir /s /q "build"

pyinstaller disparo.spec --noconfirm
if errorlevel 1 (
    echo ERRO: PyInstaller falhou. Veja o log acima.
    pause & exit /b 1
)
echo       PyInstaller OK — pasta: dist\JOTA Disparo\

:: ─── Copia wa-server.js e twilio_config para dist ────────────────
echo [5/6] Copiando arquivos extras para dist...
copy /Y "wa-server.js"        "dist\JOTA Disparo\wa-server.js"  >nul
if exist "twilio_config.json" copy /Y "twilio_config.json" "dist\JOTA Disparo\twilio_config.json" >nul
echo       OK

:: ─── Inno Setup ──────────────────────────────────────────────────
echo [6/6] Gerando instalador com Inno Setup...
if "%INNO_PATH%"=="" (
    echo       Inno Setup nao disponivel — pulando geracao do instalador.
    echo       Os arquivos compilados estao em: dist\JOTA Disparo\
    goto :fim
)

mkdir output 2>nul
"%INNO_PATH%" installer.iss
if errorlevel 1 (
    echo ERRO: Inno Setup falhou. Veja o log acima.
    pause & exit /b 1
)

:fim
echo.
echo ╔══════════════════════════════════════════════════╗
echo ║   BUILD CONCLUIDO!                               ║
if "%INNO_PATH%"=="" (
echo ║   App compilado em: dist\JOTA Disparo\           ║
) else (
echo ║   Instalador gerado em: output\JOTA_Setup.exe    ║
)
echo ╚══════════════════════════════════════════════════╝
echo.
pause
