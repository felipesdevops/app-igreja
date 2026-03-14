[Setup]
AppName=Controle Patrimonial Igreja
AppVersion=1.0.0
DefaultDirName={autopf}\ControlePatrimonialIgreja
DefaultGroupName=Controle Patrimonial Igreja
OutputDir=output
OutputBaseFilename=instalador_controle_patrimonial
Compression=lzma
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "dist\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Controle Patrimonial Igreja"; Filename: "{app}\app.exe"
Name: "{autodesktop}\Controle Patrimonial Igreja"; Filename: "{app}\app.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na area de trabalho"; GroupDescription: "Atalhos:"

[Run]
Filename: "{app}\app.exe"; Description: "Abrir Controle Patrimonial Igreja"; Flags: nowait postinstall skipifsilent
