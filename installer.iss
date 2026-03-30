; installer.iss — Inno Setup 6 Script
; Gera JOTA_Setup.exe — instalador completo para Windows
; Requer: Inno Setup 6 (https://jrsoftware.org/isdl.php)

#define AppName    "JOTA Disparo WhatsApp"
#define AppVersion "1.7"
#define AppPublisher "JW Tecnologia"
#define AppURL     "https://jwtecnologia.com.br"
#define AppExeName "JOTA Disparo.exe"
#define DistDir    "dist\JOTA Disparo"

[Setup]
AppId={{B9A3C1F2-4E7D-4A8B-9C2E-1F5D3E6A8B0C}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} v{#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
DefaultDirName={autopf}\JW Tecnologia\JOTA Disparo
DefaultGroupName=JW Tecnologia
AllowNoIcons=yes
LicenseFile=
OutputDir=output
OutputBaseFilename=JOTA_Setup
SetupIconFile=icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardSizePercent=120
; Requer Windows 10 64-bit
MinVersion=10.0.17763
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog

; Visual do wizard
WizardImageFile=compiler:WizClassicImage.bmp
WizardSmallImageFile=compiler:WizClassicSmallImage.bmp

[Languages]
Name: "portuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon";    Description: "Criar ícone na Área de &Trabalho"; GroupDescription: "Ícones adicionais:"
Name: "startmenuicon";  Description: "Criar ícone no Menu I&niciar";    GroupDescription: "Ícones adicionais:"

[Files]
; ── App Python (saída do PyInstaller) ──────────────────────────────
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; ── Dependências JS ────────────────────────────────────────────────
Source: "node_modules\*"; DestDir: "{app}\node_modules"; Flags: ignoreversion recursesubdirs createallsubdirs

; ── Arquivo de servidor Node ────────────────────────────────────────
Source: "wa-server.js"; DestDir: "{app}"; Flags: ignoreversion

; ── Config Twilio (se existir) ─────────────────────────────────────
Source: "twilio_config.json"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

; ── Ícone ───────────────────────────────────────────────────────────
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

; ── Node.js portátil (somente se node\node.exe existir) ────────────
; Se não existir, o app usa o 'node' instalado no PATH do sistema.
Source: "node\node.exe"; DestDir: "{app}\node"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
; Atalho na Área de Trabalho
Name: "{autodesktop}\JOTA Disparo"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon

; Atalho no Menu Iniciar
Name: "{group}\JOTA Disparo"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\icon.ico"; Tasks: startmenuicon
Name: "{group}\Desinstalar JOTA Disparo"; Filename: "{uninstallexe}"

[Run]
; Pergunta se deseja abrir o app ao fim da instalação
Filename: "{app}\{#AppExeName}"; Description: "Iniciar {#AppName} agora"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Remove banco de dados e logs ao desinstalar (opcional — comente para manter dados)
; Type: filesandordirs; Name: "{app}\*.db"
; Type: filesandordirs; Name: "{app}\*.log"

[Code]
function NodeDirExists: Boolean;
begin
  Result := DirExists(ExpandConstant('{src}\node'));
end;

procedure InitializeWizard;
begin
  WizardForm.WelcomeLabel2.Caption :=
    'Este assistente irá instalar o {#AppName} v{#AppVersion} no seu computador.' + #13#10 + #13#10 +
    'Recomenda-se fechar todos os programas antes de continuar.' + #13#10 + #13#10 +
    'Clique em Avançar para continuar ou em Cancelar para sair.';
end;
