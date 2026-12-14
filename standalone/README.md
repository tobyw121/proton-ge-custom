# GE-Wine (Prototyp)

Grafische Oberfläche und Startbefehl für Linux Mint 22.x / Ubuntu 24.04,
64-Bit x86. Kein offizielles Wine-, Proton- oder GE-Proton-Produkt.

Das Debian-Paket enthält die Oberfläche und einen privaten UMU-Backendstand
(`e2b203a1fdd2af9f35166f5713cb3f85d72587e2`, Version 1.4.4).
Eine separate Wine-, Steam- oder UMU-Installation ist nicht nötig.
Python/Tk, die Python-Abhängigkeiten und Vulkan-Bibliotheken installiert APT.
GE-Proton und Steam Linux Runtime werden bei Bedarf beim ersten Start bezogen;
Internet, ausreichend freier Speicher und passende Grafiktreiber sind erforderlich.
Der erste Start kann länger dauern. Es handelt sich nicht um ein Offline-Paket.

## Verpflichtende GitHub-Freigabe und unabhängiger Sperrdienst ab 0.18.0

**Alle Programmstarts benötigen eine erreichbare GitHub-Freigabe.** Vor dem Start
und danach im Abstand von zehn Sekunden wird ausschließlich diese Steuerdatei
über HTTPS abgefragt (keine GitHub-API, keine Zugangsdaten, keine Prozess-/Spieldaten
im Request):

https://github.com/tobyw121/proton-ge-custom/blob/codex/ge-wine-actions/standalone/ge-wine-control.json

```json
{"schema": 1, "disabled": 0}
```

`disabled: 0` gibt Starts frei, `disabled: 1` sperrt **alle Versionen mit dieser
Prüfung**, unabhängig von ihrer Versionsnummer. Zum Umschalten ausschließlich den
Wert in dieser Datei auf dem genannten Branch ändern und committen. Es wird kein
Remote-Code heruntergeladen oder ausgeführt. Antworten sind auf 4096 Bytes
begrenzt; Requests haben drei Sekunden Socket-Timeout. Cache-Busting vermindert
veraltete Antworten. GitHub-Veröffentlichung, Netz und Scheduling können die
Wirksamkeit verzögern; zehn Sekunden sind das Abfrageintervall, keine garantierte
weltweite Sperrfrist.

Bei Sperre, Netzfehler, fehlender Datei oder ungültiger Antwort werden neue Starts
abgewiesen und überwachte Programme beendet. **Auch bei einem Internetausfall
können dadurch ungespeicherte Daten verloren gehen.** Es gibt keinen Offline-
Freigabecache und keinen eingebauten Abschaltparameter. Fehlermeldungen erscheinen
in der GUI/CLI und im Instanzprotokoll. Versionsanzeige, Logexport und manuelles
Beenden bleiben nutzbar.

Ab 0.19 ist **ge-wine-guard im einzigen GE-Wine-DEB integriert**. Kein zweiter
Download und kein separat zu installierendes Guard-Paket sind erforderlich:

```bash
sudo apt install ./ge-wine_0.20.0_amd64.deb
systemctl --user status ge-wine-guard.service
ge-wine-guard --status
journalctl --user -u ge-wine-guard.service
```

Der Installer richtet unter Linux den systemd-Benutzerdienst und eine unabhängige
Kopie seiner Laufzeit in `/var/lib/ge-wine-guard/runtime` ein. Die Unit liegt unter
`/etc/systemd/user/ge-wine-guard.service` und startet ausdrücklich
`/var/lib/ge-wine-guard/ge-wine-guard`. Diese Dateien hängen nicht vom installierten
Frontend ab und werden nicht in dessen Liste der zu löschenden Paketdateien
aufgenommen. Der Installationshinweis benennt diesen Verbleib und den Uninstaller.
Beim Upgrade von 0.18 ersetzt das integrierte Paket das bisherige separate
`ge-wine-guard`-Paket; APT entfernt dieses alte Paket vor der neuen Einrichtung.

Der Dienst wird für Benutzeranmeldungen aktiviert und bei laufendem Benutzer-
manager sofort gestartet. Er läuft ohne Rootrechte. Er prüft dieselbe Datei alle
zehn Sekunden. Solange gesperrt, beendet er etwa sekündlich erkannte GE-Wine-
Sitzungen anhand ihrer Sitzungsmarkierung bzw. registrierter PID-Startkennungen;
fremde Wine-/Python-Prozesse werden nicht anhand ihres Namens beendet. Bereits
veröffentlichte GE-Wine-Versionen mit diesem Sitzungsprotokoll werden dadurch
ebenfalls beendet, einschließlich später gestarteter Downgrades. Ein alter
Client ohne Prüfung kann dabei zunächst kurz starten, bevor ihn der Dienst
entdeckt. Die Prüfung in aktuellen Clients verhindert bereits den Start.

`sudo apt remove ge-wine`, `sudo apt purge ge-wine` und Downgrades des Frontends
entfernen den Guard nicht. Die benötigten Skripte und die Unit bleiben vorhanden.
Der Komfortbefehl `/usr/bin/ge-wine-guard` gehört zum Frontend und wird dabei
entfernt; der unabhängige Befehl funktioniert weiterhin:

```bash
/var/lib/ge-wine-guard/ge-wine-guard --status
```

Für eine vollständige, ausdrücklich gewünschte Entfernung:

```bash
sudo apt purge ge-wine
sudo /var/lib/ge-wine-guard/uninstall
```

Der Uninstaller stoppt die Dienste erreichbarer Benutzermanager, deaktiviert
zukünftige Starts und entfernt Unit und die erhaltene Laufzeit. Es werden keine
Spiel-Prefixe, Spielstände oder Logdateien gelöscht. Ohne laufenden Benutzer-
manager wird die Entfernung bei dessen nächstem Start wirksam.

**Grenzen:** Root/Administratoren können den Dienst entfernen, Benutzer können
ihren Dienst maskieren, und veränderter Open-Source-Code kann die Prüfung
umgehen. Alte Versionen ohne passendes Sitzungsprotokoll sowie direkt gestartetes
Wine/Proton werden nicht blockiert. Ein anderer Benutzer ohne laufenden Guard ist
nicht überwacht. Ohne laufenden systemd-Benutzermanager gibt es keine unabhängige
Überwachung alter Clients. Das ist daher eine kooperative Releasesperre und keine
unumgehbare Betriebssystem-Zugriffskontrolle oder DRM. Die Linux-Servicefunktion
wird nicht als persistenter macOS-Dienst installiert; dort gilt nur die Prüfung
neuer Clients vor und während ihrer eigenen Starts.

## Paket bauen und installieren

### Mit GitHub Actions

Der Workflow **GE-Wine Debian package** in `.github/workflows/ge-wine.yml`
baut auf Ubuntu 24.04. Er startet bei Änderungen an `standalone/` oder am
Workflow selbst sowie manuell über **Actions → GE-Wine Debian package → Run workflow**.
Für den manuellen Start muss die Workflow-Datei zunächst auf dem Standardbranch
vorhanden sein. Ein Push auf einen anderen Branch startet den Workflow ebenfalls
automatisch, wenn sich die genannten Dateien ändern.

Der Job führt CLI- und GUI-Tests unter Xvfb aus, baut das Paket, installiert es
auf dem Runner und prüft den privaten UMU-Backendstart und den Desktop-Eintrag.
Unter **Artifacts** des erfolgreichen Laufs liegt
`ge-wine-mint22-ubuntu24.04-amd64` mit `.deb`, SHA256-Prüfsumme und
Launcher-Quelltextarchiv; Aufbewahrungszeit: 14 Tage.
Das Artefakt herunterladen, entpacken und wie unten installieren.
Der Job baut den Launcher; ein vollständiger Build dieses Proton-Forks und
Windows-/GPU-Tests sind darin nicht enthalten.

### Lokal

```sh
bash standalone/build_deb.sh /tmp/ge-wine-dist
cd /tmp/ge-wine-dist
sha256sum -c ge-wine_0.20.0_amd64.deb.sha256
sudo apt install ./ge-wine_0.20.0_amd64.deb
```

Anschließend im Anwendungsmenü **GE-Wine** öffnen oder:

```sh
ge-wine '/pfad/zu/programm.exe' --programmargument
ge-wine --gui
```

Bei Rechtsklick auf eine EXE kann GE-Wine über „Öffnen mit“ gewählt werden.
Das Paket ändert die Standardzuordnung nicht automatisch und ersetzt keinen
vorhandenen `wine`-Befehl.

## Installer und installierte Programme

Für Installer und die installierte Anwendung denselben Prefix verwenden:

```sh
ge-wine --prefix "$HOME/Games/mein-programm" ~/Downloads/setup.exe
ge-wine --prefix "$HOME/Games/mein-programm" \
  "$HOME/Games/mein-programm/drive_c/Program Files/Mein Programm/app.exe"
```

Ein Prefix enthält virtuelle Windows-Laufwerke, Registry und Programmdaten.
In der Oberfläche denselben Ordner im Feld „Programmordner (Prefix)“ wählen.
Ohne Angabe wird je Verzeichnis der EXE ein eigener Prefix unter
`~/.local/share/ge-wine/prefixes` gewählt.

## Version und Spiele-Fixes

Seit 0.6.1 verwendet **Icarus Phoenix GE-Proton10-34**, waehrend
**Icarus Online/VFUN und Standard GE-Proton11-11-x86_64** verwenden. Der Nutzer hat einen erfolgreichen VFUN-Start
mit dieser Version gemeldet; ein erneuter Phoenix-Test steht noch aus.
Der Download stammt aus dem offiziellen Release, wird vor dem Entpacken mit
dessen SHA512-Datei geprüft und anschließend wiederverwendet. Mit
`--proton GE-Proton` kann weiterhin ausdrücklich die jeweils neueste
GE-Proton-Version über UMU gewählt werden. Das ist **kein Quellcode-Build dieses Repositorys**. Beim Vergleich
des ursprünglichen Fork-Stands `88004a04` mit dem offiziellen GE-Proton gab es
keine eigenen zusätzlichen Proton-Patches. Künftige eigene Builds lassen sich
weiterhin über ihren entpackten Ordner auswählen:

```sh
ge-wine --proton /pfad/zum/entpackten/eigenen-build programm.exe
ge-wine --gameid umu-DEINE-SPIELKENNUNG spiel.exe
```

Der Build-Ordner muss das ausführbare Proton-Paket mit der Datei `proton`
enthalten, nicht nur den Quellcode. Spielkennungen stehen in der
[UMU-Datenbank](https://umu.openwinecomponents.org/). Ohne Kennung wird
`umu-default` verwendet; spielbezogene Fixes können dann fehlen.
Die in der gewählten GE-Proton-Version enthaltenen Patches bleiben erhalten.
Nicht jedes Windows-Programm, jede Steam-Funktion oder jedes Anti-Cheat-System
funktioniert damit. Nur vertrauenswürdige Programme ausführen; Wine ist keine
Sicherheitsisolierung.

## Icarus Phoenix: RTX 2070 und RTX 3060

Das Profil `icarus-phoenix` und der Menüeintrag **Icarus Phoenix (GE-Wine)**
sind für beide Grafikkarten identisch. Seit Version 0.3.0 ist die Standardauswahl
**Automatisch erkennen**: Ein Ordner namens `ICARUS_Phoenix` (auch mit Leerzeichen
oder Bindestrich) mit `Launcher.exe` und einem Verzeichnis `Bin64` wird erkannt.
Ein anderer Installationsordner lässt sich ausdrücklich über das Profil auswählen.
`--profile standard` deaktiviert die Erkennung.
Dies ist ein Start- und Diagnoseprofil, kein gemessener Performance-Patch
und keine neu kompilierte Proton-Version. Ein aktueller, zur DXVK-Version
passender NVIDIA-Vulkan-Treiber muss auf dem Rechner installiert sein.

Den Client über die [offizielle Downloadseite](https://icarus-phoenix.online/download)
beziehen und entpacken. Die Seite nennt etwa 30 GB freien Speicher und den
Start über `Launcher.exe` **im ursprünglichen Spielordner**:

```sh
ge-wine '/pfad/ICARUS_Phoenix/Launcher.exe'
# Alternativ ausdrücklich auswählen:
ge-wine --profile icarus-phoenix '/pfad/ICARUS_Phoenix/Launcher.exe'
```

Seit 0.4.2 verwendet das Icarus-Profil den separaten Prefix
`~/.local/share/ge-wine/prefixes/icarus-ge10-34-clean`. Die Oberfläche trägt
diesen Pfad bereits ein. Der zuvor mit Proton 11 verwendete Ordner
`icarus-ge10-frisch` bleibt erhalten und wird nicht automatisch übernommen.
Ein explizites `--prefix` hat Vorrang; mehrere Spielinstallationen müssen bei Bedarf getrennte
Prefixe bekommen. Launcher, Spiel und Installer des Icarus-Profils verwenden
standardmäßig denselben Prefix.

### Automatische Visual-C++- und Shader-Compiler-Einrichtung

Vor dem Spiel-/Launcher-Start im Icarus-Profil richtet GE-Wine die Winetricks-
Pakete `vcrun2008`, `vcrun2010`, `vcrun2012`, `vcrun2013` und `vcrun2015` im
gewählten Prefix ein. Ab 0.4.3 kommt `d3dcompiler_43` hinzu: Winetricks installiert
Microsofts Shader-Compiler und setzt dessen native DLL-Übersteuerung. Dabei wird die private UMU-Schnittstelle
`umu-run winetricks <paket>` verwendet; UMU startet Winetricks mit `-q`.
Es wird kein System-Wine installiert. Microsoft-Installer werden durch
Winetricks heruntergeladen und mit dessen normalen Prüfsummenprüfungen verwendet.
Eine Internetverbindung ist bei der Ersteinrichtung erforderlich.

Die bestätigten Einträge in `<prefix>/winetricks.log` bestimmen, welche Pakete
noch fehlen. Eine vorhandene `vcrun2017`-, `vcrun2019`- oder `vcrun2022`-
Installation erfüllt die VC++-2015/14-Anforderung und wird nicht heruntergestuft.
Eine Sperre je Prefix verhindert parallele Ersteinrichtungen durch GE-Wine.
Ein Fehler oder fehlender Installationseintrag stoppt den Launcher-Start;
beim nächsten Versuch werden nur die noch fehlenden Pakete erneut versucht.
Manuell ausgeführte Installer unter `Redist` lösen keine zusätzliche automatische
Einrichtung aus.

Zum Überspringen dient der Haken **Icarus: VC++ und Shader-Compiler automatisch einrichten**
oder beispielsweise:

```sh
ge-wine --no-prerequisites --profile icarus-phoenix '/pfad/ICARUS_Phoenix/Launcher.exe'
```

Bestehende Prefixe werden mit der Version des gewaehlten Profils verwendet. Es wird keine automatische Prefix-Kopie erstellt. Nach dem Wechsel
diesen Prefix nicht mit GE10 zurueckstufen. Vor dem Update Spiel und Launcher schliessen.
Die VC++-Einrichtung ist kein bestätigter Fix für den zuvor beobachteten
Stacküberlauf des Launchers. Der Launcher bringt selbst .NET Core 3.1.32 mit;
VC++-Pakete ersetzen diese Laufzeit nicht. Die Setup-Steuerung wird mit einem
Test-Backend geprüft; die Microsoft-Installer und der Phoenix-Start müssen
noch auf dem Zielrechner geprüft werden.

GE-Proton übernimmt DX9/DX11 über DXVK. Das Profil entfernt eine geerbte
`PROTON_USE_WINED3D`-Einstellung, damit nicht versehentlich der OpenGL-Pfad
verwendet wird. Es erzwingt weder einen Grafikmodus im Spiel noch verändert
es Spieldateien. Welche DX-Modi der aktuelle Phoenix-Client anbietet, muss
im Launcher/Spiel geprüft werden; die Server-Webseite dokumentiert das nicht.

Für den ersten Test:

```sh
ge-wine --profile icarus-phoenix --diagnostics '/pfad/ICARUS_Phoenix/Launcher.exe'
```

Das DXVK-HUD zeigt GPU, Direct3D-Modus, FPS, Framezeiten und Shader-Compiler-
Aktivität. Seit 0.4.1 werden außerdem `DXVK_LOG_LEVEL=info`, `PROTON_LOG=1`
und `PROTON_LOG_DIR` gesetzt. Proton- und DXVK-Protokolle liegen gemeinsam
neben dem Prefix in einem Ordner mit Endung `-logs`. `steam-default.log`
entsteht beim Proton-Start; `*_d3d9.log` bzw. `*_d3d11.log` entstehen erst,
wenn ein Prozess die jeweilige Grafikbibliothek initialisiert. Ein leerer
DXVK-Ordner beweist daher nicht, dass das Spiel erfolgreich gestartet ist. Bei einem Hybrid-Laptop zusätzlich `--nvidia-offload`
verwenden bzw. den entsprechenden Haken in der Oberfläche setzen. Auf einem
Desktop mit nur einer GPU ist das normalerweise nicht nötig.

Mit `--low-latency` lässt sich experimentell die Render-Warteschlange für
DX9 und DX11 auf einen Frame begrenzen. Das kann die Eingabelatenz verringern,
aber FPS oder Gleichmäßigkeit verschlechtern; deshalb ist es standardmäßig
ausgeschaltet. Für einen Vergleich dieselbe Szene, Auflösung und Qualität
mehrmals mit und ohne diese Option testen und den Shader-Cache warm laufen
lassen. Es werden keine pauschalen Async-, Speicher- oder Thread-Tweaks erzwungen.

Profilübergabe, gemeinsamer Prefix, Diagnose und GPU-Optionen werden mit einem
Test-Backend geprüft. Der vollständige Phoenix-Client und die beiden echten
Grafikkarten standen hier nicht für einen Spiel-/Performance-Test bereit.

## Prüfung und Grenzen

```sh
python3 -m unittest discover -s standalone/tests -v
```

Die automatisierten Tests prüfen Argumente, Pfade, Prefixe, Backendwahl und
Fehlerweitergabe. Sie ersetzen keine Windows-/GPU-Integrationstests auf Mint.
Mit `DISPLAY` wird zusätzlich die Oberfläche samt Prozessstart geprüft;
ohne Anzeige wird dieser Test übersprungen. In der Cloud wurde dieser Test mit
Xvfb ausgeführt. Das gepackte UMU-Backend wurde über `python3 -m umu --version`
geprüft. Ein vollständiger Windows-Start wurde nicht ausgeführt: Die Cloud
verweigert das Schreiben von `/proc/self/uid_map` für Benutzer-Namensräume.
Ein Test auf einer echten Mint-22-Installation steht aus.
Ein voller Build dieses Proton-Forks
scheiterte zuvor beim SDK-Import an 32 GiB Speicher mit Docker `vfs`.
Dieser Launcher benötigt den großen Build-SDK-Container nicht.

Das Paket enthält UMU unter GPL-3.0; dessen vollständiger zugehöriger
Quelltextstand liegt unter `/usr/share/doc/ge-wine/umu-source.tar.gz`.
Weitere Lizenzhinweise stehen in den jeweiligen UMU-Quelldateien.

## Icarus Online / VFUN und Phoenix ab 0.5.0

Phoenix verwendet ab 0.6.1 GE-Proton10-34, Online/VFUN GE-Proton11-11-x86_64.
Beide Profile richten VC++ 2008–2015 sowie
Microsofts `d3dcompiler_43` mit nativer DLL-Einstellung ueber UMU/Winetricks ein.
Bereits bestaetigte Pakete werden uebersprungen. `--no-prerequisites` bzw. der
Haken in der GUI schalten diese Einrichtung fuer beide Profile ab.

| Profil | Standard-Prefix |
| --- | --- |
| `icarus-phoenix` | `~/.local/share/ge-wine/prefixes/icarus-ge10-34-clean` |
| `icarus-online` | `~/.local/share/ge-wine/prefixes/icarus-vfun` |

Der Phoenix-Ordnername bleibt erhalten und wird wieder mit GE10 verwendet.
Die bestehenden Prefixe bleiben erhalten, ohne neue
Kopie oder automatische Sicherung. Vorhandene alte Sicherungen bleiben erhalten.
Ein ausdruecklich gewaehlter Prefix oder Proton-Build hat weiterhin Vorrang.

```sh
ge-wine --gui --profile icarus-phoenix
ge-wine --gui --profile icarus-online
ge-wine --profile icarus-online \
  "$HOME/.local/share/ge-wine/prefixes/icarus-vfun/drive_c/VFUN/VLauncher/VFUNLauncher.exe"
```

Im Anwendungsmenue gibt es fuer beide Profile einen eigenen Eintrag. Die GUI
passt den vorgeschlagenen Prefix an Profil und Programmdatei an, behaelt aber
einen individuell eingegebenen Prefix bei. Die automatische Erkennung erkennt
`Icarus_Online/Bin64` sowie VFUN-Launcher unter einem VFUN-Verzeichnis mit
installiertem `Icarus_Online/Bin64`. Ein beliebiger VFUN-Launcher ohne diese
Spielinstallation bekommt nicht automatisch das Icarus-Profil. Fuer den
VFUN-Installer im Downloads-Ordner das Online-Profil ausdruecklich auswaehlen.

Es werden keine GameGuard-Dateien veraendert und keine Anti-Cheat-Funktionen
abgeschaltet. Die frueher getestete EXE-Header-Korrektur fuer Installer wird
nicht automatisch angewandt. Die Grafikoption `d3d9.floatEmulation` wird nicht
erzwungen. Explizite DXVK-Umgebungsvariablen bleiben wirksam.

## Shader-Korrektur ab 0.4.3

Im Icarus-Profil wird der Microsoft-Shader-Compiler `d3dcompiler_43` vor dem
Spielstart automatisch über denselben UMU-/Proton-Build im gewählten Prefix
eingerichtet. Der Nutzer hat bestätigt, dass dessen manuelle Installation die
Darstellungsprobleme auf seinem Setup behebt. Zuvor meldete Wines eingebauter
Compiler wiederholt `E5001: Modifiers are not allowed on casts`.

Bestehende Prefixe bekommen nur das fehlende Paket; bestätigte Installationen
werden nicht erneut ausgeführt. Bereits manuell installiertes `d3dcompiler_43`
wird anhand des Winetricks-Protokolls erkannt. Die Einstellung gilt nur für das
Icarus-Profil (auch bei automatischer Erkennung); `--no-prerequisites` schaltet
auch diese Installation ab. Ab 0.5.0 gilt dies fuer beide Icarus-Profile;
Die profilabhaengige Proton-Version wird mit den bisherigen Prefix-Pfaden verwendet. Es gibt keine Änderung an den Spieldateien und keinen neuen Proton-Build.

Die Steuerung ist automatisiert mit einem Test-Backend geprüft. Ein neuer
Spieltest der automatischen Installation auf dem Zielrechner steht noch aus.

## Sofort beenden und Desktop-Verknuepfungen ab 0.6.0

In der GUI beendet **Sofort beenden** die aktuelle gestartete GE-Wine-Anwendung
und ihre erfassten Kindprozesse hart. Die GUI bleibt offen. Nicht gespeicherte
Aenderungen der Anwendung koennen verloren gehen. Ein laufender Proton-Download
wird kooperativ nach dem aktuellen Netzwerkzugriff abgebrochen. Die automatische
Laufzeit-Einrichtung setzt beim naechsten Start bei fehlenden Paketen wieder an.

Alle von dieser Version gestarteten Sitzungen des aktuellen Linux-Benutzers,
auch andere GE-Wine-GUI-Fenster und abgekoppelte markierte Kindprozesse:

```sh
ge-wine --kill-all
```

GE-Wine startet Backend-Aufrufe in eigenen Prozessgruppen und markiert deren
Umgebung mit einer Sitzungs-ID. Kontrollprozesse werden mit PID und Linux-
Startzeit registriert; veraltete PID-Eintraege duerfen keine anderen Prozesse
beenden. Es wird nicht pauschal nach `wine` oder `python` gesucht. Bereits vor
diesem Update gestartete unmarkierte Sitzungen sind nicht automatisch erfasst.
Die Prozessverwaltung ist mit echten Linux-Kindprozessen getestet; das Verhalten
abgekoppelter Prozesse innerhalb der UMU-Runtime muss auf dem Zielrechner
ueberprueft werden.

Beim ersten GUI-Start erstellt GE-Wine eine eigene Desktop-Verknuepfung.
Beim Start einer normalen Anwendung wird ein direkter Desktop-Link angelegt.
Nach einem erfolgreichen Installer-Lauf werden neue/geaenderte Windows-Links
(`.lnk`) aus Windows-Desktop und Startmenue als GE-Wine-Desktop-Links uebernommen.
Deinstallationslinks werden ausgeschlossen. Fuer Icarus Online wird der installierte
VFUNLauncher erkannt. Die Windows-Links starten ueber Wines `start.exe /unix`;
ihr Windows-Ziel und Arbeitsverzeichnis bleiben in der `.lnk` enthalten.

Jeder Link behaelt das aufgeloeste Profil, den Prefix, die
Spielkennung und die gewaehlten Diagnose-/Grafikoptionen. Ab 0.6.1 folgen neue
Links der Proton-Profilvorgabe. Eine ausdruecklich ausgewaehlte Proton-Version
wird weiterhin fest gespeichert. Der Zielpfad wird
absolut gespeichert. Desktop-Exec-Argumente werden ohne Shell geschrieben und
fuer Leerzeichen, Prozentzeichen, Anfuehrungszeichen und andere Sonderzeichen
maskiert. Ein erneuter Start aktualisiert denselben GE-Wine-Link.

Installiert ein Programm ohne Windows-Verknuepfungen, kann GE-Wine dessen
Startprogramm nicht immer automatisch bestimmen. Dann die installierte EXE
in der GUI auswaehlen und **Desktop-Verknuepfung erstellen** anklicken, oder:

```sh
ge-wine --create-shortcut --profile icarus-online \
  --prefix "$HOME/.local/share/ge-wine/prefixes/icarus-vfun" \
  '/pfad/zur/installierten/Anwendung.exe'
```

`--create-shortcut` erstellt nur den Link und startet weder Programm noch
Laufzeit-Einrichtung. Die Verknuepfungen verwenden den Desktop aus
`~/.config/user-dirs.dirs` bzw. `XDG_CONFIG_HOME`, zum Beispiel `Schreibtisch`.
Ist der Desktop dort deaktiviert, werden keine Dateien im Home-Verzeichnis
abgelegt. Neue Links sind ausfuehrbar; wenn verfuegbar wird `gio` fuer die
Vertrauensmarkierung verwendet. Abhaengig vom Desktop kann beim ersten Start
noch eine Bestaetigung erforderlich sein. Das Debian-Paket schreibt bei der
Installation als root nicht auf den Desktop eines geratenen Benutzers.

## Getrennte Proton-Versionen ab 0.6.1

- Icarus Phoenix: GE-Proton10-34, inklusive SHA512-geprueftem Download.
- Icarus Online / VFUN: GE-Proton11-11-x86_64.
- Die GUI passt die vorgeschlagene Version beim Profilwechsel automatisch an.
- `--proton` oder eine manuell gewaehlte Version haben weiterhin Vorrang.
- Neue Desktop-Links ohne explizite Versionswahl folgen der Profilvorgabe.

Alte Phoenix-Links aus 0.5.0/0.6.0 enthalten moeglicherweise einen festen
GE11-Pfad. In der neuen GUI Phoenix auswaehlen und den Link mit
**Desktop-Verknuepfung erstellen** erneuern. Es gibt keinen automatischen
Prefix-Wechsel und keine neue Prefix-Kopie. Wurde ein Phoenix-Prefix bereits
mit GE11 verwendet, ist die Kompatibilitaet beim Wechsel zurueck auf GE10
auf dem Zielrechner zu pruefen; es wird kein Wiederherstellungserfolg behauptet.

## GE-Memory: nativer Linux-Speicherinspektor ab 0.7.0

Das Paket enthaelt eine eigene Python/Tk-Anwendung mit Menueeintrag **GE-Memory**:

```sh
ge-memory
ge-memory --list
ge-memory --pid 12345
```

GE-Memory ist eine unabhaengige erste Implementierung mit grundlegenden
Speichereditor-Funktionen. Es ist kein vollstaendiger Cheat-Engine-Fork und
benoetigt keine Windows-Cheat-Engine-EXE.

- Eigene Prozesse auswaehlen; Filter fuer GE-Wine/Wine anhand der Prozessumgebung.
- Exakte Zahlensuche: Int8/16/32/64, UInt8/16/32/64, Float32/64 und Bool; little-endian.
- Standardmaessig automatische Suche ueber alle darstellbaren Zahlentypen.
- Folgesuche: gleich, geaendert, unveraendert, gestiegen oder gesunken.
- Ausgewaehlte Werte typgerecht schreiben, zuruecklesen und maximal 64 Treffer einfrieren (alle 300 ms).
- 2000 Treffer nach Typen verteilt anzeigen; standardmaessig maximal 100000 Treffer je Typ.
- Suche abbrechen; Standardlimit 0 = alle geeigneten Speicherbereiche, optional begrenzbar bis 65536 MiB.

Standardmaessig werden les-/schreibbare private Speicherbereiche und natuerlich
ausgerichtete Werte durchsucht. Gemeinsamer RAM und ungerichtete Suche sind optional.
Geraetemappings unter /dev werden uebersprungen; /dev/shm ist fuer gemeinsamen RAM zugelassen. Das Limit zaehlt auch uebersprungene Bereiche;
kein Treffer bedeutet bei begrenzter Suche nicht, dass der Wert nirgendwo existiert.
Float-Suche vergleicht exakte gepackte Werte, ohne Toleranzintervall. Die Tabelle zeigt den aktuellen Wert, den Wert der letzten Suche, den Erstwert
und den Typ getrennt. Live-Anzeige veraendert die Vergleichsbasis der Folgesuche nicht.
Eine neue Erstsuche oder Prozessauswahl entfernt bisherige Freeze-Eintraege.
PID und Prozessstartzeit werden beim Zugriff geprueft, damit eine wiederverwendete
PID nicht versehentlich als derselbe Prozess behandelt wird.

### Gemeinsam mit GE-Wine starten

1. GE-Memory öffnen und **Programm starten …** anklicken.
2. EXE auswählen; GE-Memory startet die Anwendung im Hintergrund.
3. Die automatische Prozessauswahl abwarten oder bei mehreren Kandidaten
   den eigentlichen Spielprozess wählen; bei Icarus kann dieser ebenfalls
   `Launcher.exe` heißen.
4. Datentyp und sichtbaren Wert eingeben, Erstsuche ausfuehren und durch weitere
   Suchlaeufe eingrenzen. Wert aendern bzw. einfrieren nur an bekannten Treffern.

Linux entscheidet ueber den Zugriff auf `/proc/<pid>/mem`. GE-Memory verwendet
keine automatische Root-Ausfuehrung und aendert weder Yama noch andere
System-Schutzregeln. Beim ueblichen `ptrace_scope=1` hilft der Start als
Kindprozess des Inspektors. Bereits ausserhalb dieses Baums laufende Wine-Server,
strengere Systemregeln und geschuetzte Prozesse koennen weiterhin den Zugriff
verhindern. In diesem Fall wird ein Zugriffsfehler angezeigt, keine scheinbar
erfolgreiche leere Suche. Speicherfehler koennen die Zielanwendung zum Absturz
bringen; beim Beenden des Zielprozesses wird Einfrieren gestoppt.

`--random-name` setzt optional einen kosmetischen Linux-Prozessnamen. Es ist
keine Tarnung: Prozessargumente, GUI-Titel und Speicherzugriffe bleiben sichtbar.
Es gibt keine Zusage fuer GameGuard-/Anti-Cheat-Kompatibilitaet. Kernel-Debugger,
Assembler, Pointer-Scanner und Cheat-Engine-Tabellen werden in dieser ersten
Version nicht implementiert.

Die Tests pruefen Lesen, Schreiben, Suchgrenzen, Folgesuche, PID-Identitaet und
GUI-Suche samt Freeze/Freigabe an echten selbst gestarteten Linux-Testprozessen.
In der Cloud ist der Schreibtest ausserhalb der schreibgeschuetzten Sandbox
noetig; der Zugriff bleibt auf diese Testprozesse beschraenkt. Ein echter
Proton-/Icarus-Speichertest ist hier weiterhin nicht moeglich und steht auf dem
Zielrechner aus. Phoenix bleibt auf GE10-34, Online auf GE11-11.

## Live-Werte, Datentypen und Spielerkennung ab 0.8.0

**Automatisch** durchsucht in einem Durchlauf alle numerischen Darstellungen,
die den eingegebenen Wert repraesentieren koennen. Werte ausserhalb des jeweiligen
Typbereichs werden fuer diesen Typ uebersprungen. Text, Bytefolgen und Pointer-
Scanner sind damit nicht implementiert. Ein Rohspeicher enthaelt keine verlaessliche
Information ueber den urspruenglichen C/C++-Datentyp; dieselbe Adresse kann deshalb
mehrfach mit verschiedenen passenden Typen auftauchen. Die gewaehlte Trefferzeile
bestimmt beim Schreiben exakt Typ und Bytebreite, unabhaengig vom aktuellen
Suchtyp-Feld. Bool erlaubt nur 0/1 oder true/false. Ueberlaeufe und widerspruechliche
ueberlappende Schreibziele werden vor dem ersten Schreibzugriff abgelehnt.

Das Trefferlimit ist pro Typ getrennt, damit haeufige Byte-Werte keine Float-
oder Int64-Treffer verdraengen. **Treffer/Typ** ist zwischen 100 und 1000000
einstellbar. Hohe Grenzen benoetigen entsprechend viel RAM. Das Speicherlimit
0 umfasst alle geeigneten virtuellen RAM-Bereiche, nicht nur residenten RSS.
Trefferlimits, uebersprungene Bereiche und Teilscans werden im Status angezeigt.
Folgesuche und Live-Ansicht buendeln benachbarte Werte in seitenweisen Lesezugriffen.

Die Live-Anzeige aktualisiert den sichtbaren Tabellenbereich und ausgewaehlte
Treffer alle 300 ms. Aenderungen werden kurz farbig markiert; das Feld **Neuer Wert**
wird dabei nicht laufend ueberschrieben. Folgesuchen vergleichen gegen den letzten
Suchlauf. Erstwerte bleiben erhalten. Einfrieren schreibt ebenfalls mit dem
Treffertyp; nach einer Folgesuche weggefilterte Freeze-Treffer werden freigegeben.

Nach **Schreiben** wird der Prozessspeicher sofort zurueckgelesen. Stimmt er schon
nicht mehr mit dem Zielwert ueberein, meldet die GUI dies. Eine Anwendung kann
Werte spaeter neu berechnen oder aus Serverdaten wiederherstellen. Erfolgreiches
Ruecklesen belegt den RAM-Wert zu diesem Zeitpunkt, nicht eine serverseitige
Aenderung oder die Wahl des richtigen logischen Spielwerts. Mehrere getrennte
Schreibadressen bilden keine atomare Transaktion.

**Spiel erkennen (>1 GiB)** beruecksichtigt Hauptprozesse des aktuellen Benutzers
mit GE-Wine-/Wine-Zuordnung und mehr als 1 GiB RSS. Threads werden nicht einzeln
behandelt; VFUN-/Icarus-Patcher, GameGuard und bekannte Runtime-Helfer werden
als Kandidaten ausgeschlossen. Ein eindeutiger Kandidat wird vorausgewaehlt,
ein einzelner CryGame.dll-Kandidat hat Vorrang. Bei mehreren unklaren Kandidaten
ist die Auswahl manuell. Bereits gewaehlte Zielprozesse werden nicht allein
wegen eines anderen RAM-Verbrauchs gewechselt. **Hauptprozess**, RSS und
Kandidaten-Markierung erscheinen in der Prozessauswahl. RAM-Verbrauch allein
beweist keine Spieleigenschaft und die Auswahl gibt keine zusaetzlichen Zugriffsrechte.


## GE-Memory ab 0.9.0

Die dunkle Oberfläche führt von der Prozessauswahl über die Suche zur Bearbeitung.
Erstsuche sucht einen exakten Wert; der Vergleich gilt nur für die Folgesuche.
Nicht verfügbare Aktionen sind deaktiviert. Automatisch berücksichtigt alle elf Datentypen.

Die Trefferliste lässt sich nach Typ filtern und mit 500 Treffern je Seite vollständig
durchblättern. Aktuelle Werte werden live gelesen, Änderungen kurz gelb markiert.
„Live-Werte“ pausiert nur die Anzeige; eingefrorene Werte bleiben fixiert.
Letzte Suche und Erstwert bleiben als Vergleich erhalten. Einfrieren schreibt den
eingegebenen Wert regelmäßig, Freigeben beendet dies für die Auswahl.

Schreiben verwendet den ursprünglichen Datentyp und liest das Ergebnis zurück.
Strg+C kopiert ausgewählte Adressen, Strg+F fokussiert den Suchwert, Strg+R
aktualisiert Prozesse, Eingabe startet Erst- oder Folgesuche, Escape bricht eine Suche ab.
Beim Prozesswechsel werden Treffer und Fixierungen verworfen.


## Automatische Prefix-Aufzeichnung ab 0.10.0

Jeder Start über CLI, GUI oder eine GE-Wine-Verknüpfung erzeugt einen eigenen Ordner:
`<Prefix>/logs/JJJJ-MM-TT_HH-MM-SS_Mikrosekunden_Sitzung/`. Der genaue Pfad steht
auch in der Konsole bzw. im GUI-Protokoll. Bereits beim Einrichten der Laufzeiten
werden Ausgaben gesammelt. Wiederholte und gleichzeitige Starts überschreiben sich nicht.

- `session.json`: Profil, Proton-Pfad, Startaufruf, Arbeitsordner, ausgewählte
  Diagnosevariablen, Start-/Endzeit, Rückgabecode und noch beobachtete Prozesse.
- `console.log`: zeitgestempelte GE-Wine-Meldungen, stdout und stderr. Die
  Konsolenausgabe bleibt gleichzeitig sichtbar.
- `events.jsonl`: direkte Aufrufe mit Start/Ende und Rückgabecode sowie alle 250 ms
  beobachtete Prozesse mit PID, Startkennung, Elternprozess, Namen, ausführbarer
  Datei und Befehlszeile. Prozesse mit derselben Prefix-Variable werden als
  `shared-prefix` gekennzeichnet, weil sie auch zu einer anderen Sitzung gehören können.
- `calls/0001/`, `calls/0002/`, …: Proton- und DXVK-Dateien je Backend-Aufruf,
  damit z. B. Winetricks und der anschließende Spielstart sich nicht überschreiben.
  Die Dateien werden direkt von der gewählten Laufzeit erzeugt. Wine erhält
  zusätzlich Prozess-, DLL- und Exception-Diagnosekanäle. Ausführliche Thread-
  und Modul-Traces werden erst mit `--full-trace` aktiviert.

Die Aufzeichnung läuft bis zum Ende des gestarteten Backends und seiner offenen
Ausgabekanäle. Dauerhaft verbleibende Hintergrundprozesse stehen im Abschlussbericht.
Sehr kurze Linux-Prozesse können zwischen zwei Stichproben fehlen; Wine-Prozesslogs
und direkt protokollierte Aufrufe ergänzen diese Stichproben. Abbrüche durch
Stromausfall oder SIGKILL/SIGTERM können den Abschlussbericht verhindern.
Das ist keine vollständige Kernel-/Systemaufruf-Aufzeichnung.

Zusätzlich für Wine-API-Aufrufe:

```bash
ge-wine --full-trace --prefix "$HOME/.local/share/ge-wine/prefixes/icarus-vfun" /pfad/VLauncher.exe
```

Alternativ in der GUI „API-Aufrufe aufzeichnen“ aktivieren. Dies ergänzt die
Wine-Kanäle `relay` und `snoop`; deren Abdeckung hängt von Wine und der Anwendung
ab. Es werden damit keine beliebigen nativen Linux-Funktionsaufrufe aufgezeichnet.
Die Option kann sehr stark bremsen und enorme Logdateien erzeugen. Es gibt keine
automatische Löschung oder Größenbegrenzung. `--diagnostics` schaltet weiterhin
zusätzlich das GPU-/FPS-HUD ein; Dateilogs werden auch ohne diesen Schalter erstellt.

Die Aufzeichnungsordner werden mit 0700, die GE-Wine-eigenen Dateien mit 0600
angelegt. Das gesamte Prozess-Environment wird nicht gespeichert. Befehlszeilen,
Programm-Ausgaben und API-Traces können trotzdem Anmeldedaten enthalten; vor dem
Weitergeben prüfen. Externe Proton-/DXVK-Dateien verwenden deren eigene Dateirechte
innerhalb des geschützten Ordners.

## Präzisere RAM-Suche ab 0.10.0

Unter „Suchoptionen“ lässt sich eine absolute Float-Toleranz einstellen, z. B.
`0,1`, wenn die Anzeige gerundet `17,3` zeigt, im RAM aber `17,25` steht. Sie gilt
für Float32/Float64 in Erst- und Folgesuche; die tolerante Erstsuche ist langsamer.
`0` bleibt die schnelle exakte Suche. Die Treffer speichern stets die tatsächlich
gelesenen Bytes, einschließlich Erstwert und Vergleichswert.

Folgesuchen unterstützen zusätzlich „Nicht gleich“, „Groesser als“, „Kleiner als“,
„Zwischen“ (einschließlich Grenzen) sowie „Um Wert gestiegen/gesunken“. Bei „Zwischen“
ist der Suchwert die Untergrenze; die Obergrenze erscheint gesondert. Toleranz gilt
auch für Float-Vergleiche und Änderungen. Integer werden weiterhin exakt behandelt.
Die Vergleiche beziehen sich auf die letzte Suche, nicht auf die laufende Anzeige.
Dies grenzt numerische Kandidaten ein; daraus lässt sich keine verlässliche Bedeutung
einer Spielvariable oder ein serverseitiger Wert ableiten.


## Speedhack (experimentell)

Für bereits laufende Programme unter Linux:

1. Den Spielprozess in GE-Memory auswählen.
2. Faktor eingeben und **Speedhack aktiv** einschalten.
3. GE-Memory lädt die Zeitbibliothek bei Bedarf nach und verbindet sie mit den
   unterstützten Zeitimporten. Kein vorbereiteter Start ist für diesen Weg nötig.
4. Ausschalten setzt auf 1× zurück; der gewünschte Faktor bleibt erhalten.
   Änderungen mit **Faktor anwenden** bestätigen. Erlaubt sind 0,05× bis 20×.

Das Einklinken läuft im Hintergrund über den mitgelieferten Paketbestandteil GDB.
Es verwendet ausschließlich eigene Prozesse und die normalen Linux-Debuggerrechte.
Prozess-ID und Startkennung werden vor dem Laden auch im angehaltenen Ziel geprüft.
GDB liest Zielbibliotheken über `/proc/<PID>/root`, damit Steam-Runtime-
Bibliotheken nicht mit denen des Hosts verwechselt werden. Thread-Meldungen wie
`New LWP` sind im Debugger abgeschaltet. Vollständige Diagnoseprotokolle bleiben
benutzerprivat als `debugger-<PID>-<Startkennung>-*.log` im Verzeichnis
`$XDG_STATE_HOME/ge-wine/attached-speed/` (Standard `~/.local/state/`).
Der Fehlerdialog zeigt einen kurzen Auszug mit Fehlerursachen und dem Logpfad,
keine komplette Thread-Liste. Ladefehler von `dlopen`/`dlsym` werden ausgegeben;
fehlende Zeitimporte werden nur bei bestätigter Rückgabe 0 so bezeichnet.
Zugriffsverweigerungen durch Linux/Yama, Container oder andere Schutzmechanismen
werden angezeigt; GE-Memory ändert keine Schutzregeln und erhöht keine Rechte.
Das Einklinken kann den Zielprozess kurz unterbrechen und ist experimentell.

**Abdeckung:** Nachträgliches Einklinken unterstützt dynamisch gelinkte Linux-
x86-64-Prozesse mit bereits geladenen ELF-Importen von `clock_gettime` (PLT/GOT).
Die ursprünglichen Seitenschutzrechte werden nach der Anpassung wiederhergestellt.
Es gibt keine Änderung von vDSO, Funktionsprologen oder Anti-Cheat-Komponenten.
Bereits gespeicherte Funktionszeiger, direkte Systemaufrufe, statische Programme,
später neu geladene Module und native 32-Bit-Ziele werden damit nicht vollständig
abgedeckt. Dass eine Bibliothek geladen ist oder Zeitimporte gefunden wurden,
beweist noch keine Wirkung im jeweiligen Spiel. Die Anzeige unterscheidet
angeforderte und durch Zeitabfragen bestätigte Faktoren.
Icarus-/UMU-Echtbetrieb und Anti-Cheat-Kompatibilität sind nicht bestätigt.

Alternativ kann **Programm starten …** die EXE weiterhin direkt über GE-Wine mit
vorbereiteter Zeitbibliothek starten (auch native 32-Bit-Laufzeiten). Dann werden
unterstützte Zeitimporte bereits beim Start gebunden. Der gestartete Prozess wird
automatisch ausgewählt, sobald seine Zeitbibliothek bereit ist; ein später
startender eindeutiger Spielprozess wird ebenfalls erkannt. Bei mehreren
Kandidaten selbst auswählen. Eine manuelle Auswahl beendet diese Automatik.
Ein ausgewählter bestehender Prozess liefert für diesen Programmstart Prefix,
Protonpfad und Spielkennung; ohne Auswahl gelten die GE-Wine-Profilvorgaben.
Startdiagnosen liegen unter `~/.local/state/ge-memory/launches/` bzw.
`$XDG_STATE_HOME/ge-memory/launches/`, Instanzlogs weiterhin im Prefix.

Beide Wege skalieren `CLOCK_MONOTONIC` und `CLOCK_MONOTONIC_RAW` pro Prozess.
Der akkumulierte virtuelle Zeitwert bleibt beim Faktorwechsel erhalten.
Systemuhr, Kalenderzeit und andere Prozesse bleiben unverändert. Direkte CPU-Zähler,
Wine-GetTickCount aus gemeinsamem Serverspeicher, eigene Engine-Timer, Warteaufrufe
und serverseitige Spielzeit werden nicht vollständig skaliert. Gemischte Zeitquellen
können die Kompatibilität beeinträchtigen.

Beim regulären Schließen von GE-Memory werden geänderte Faktoren auf 1× zurückgesetzt.
Die nachgeladene Bibliothek und die gebundenen Importe bleiben bis zum Prozessende
vorhanden; Deaktivieren bedeutet normale Zeitrate, kein unsicheres Entladen.
Ein harter Abbruch kann den Faktor bis zum manuellen Reset oder Prozessende aktiv
lassen. Beim vorbereiteten GE-Wine-Start stellt zusätzlich dessen Sitzungsende 1×
wieder her; für nachträglich verbundene Prozesse gilt diese Zusatzsicherung nicht.

CLI-Steuerung für bereits verbundene/vorbereitete Prozesse:

```bash
ge-memory --pid 12345 --speed 2
ge-memory --pid 12345 --speed-status
ge-memory --pid 12345 --speed 1
```

Die CLI meldet den Zustand als JSON (`pending: true` bis zur nächsten unterstützten
Zeitabfrage). Steuerdateien sind benutzerprivat und an PID/Startkennung gebunden.
Bei nachträglicher Verbindung steht der Registrierungseintrag unter
`$XDG_STATE_HOME/ge-wine/attached-speed/` (Standard `~/.local/state/`), Bibliothek,
Steuerdatei und `commands.jsonl` in einem privaten `/tmp/ge-memory-attach-*`-Ordner
des Zielprozesses. Diese Dateien werden während der Prozesslaufzeit nicht entfernt.
Beim vorbereiteten Start archiviert GE-Wine die Faktoranforderungen als
`speed-commands.jsonl` im datierten Instanzlog und entfernt den Steuerordner am Ende.

Für den Quellbau werden `gcc-multilib` und `libc6-dev-i386`, für das Einklinken GDB
mit Python-Unterstützung benötigt. `build_speed.sh` baut beide Bibliotheksarchitekturen
und beide C-Quelldateien; der Paketbau erledigt dies automatisch. Für Entwicklung
lässt sich `GE_WINE_SPEED_LIBRARY_DIR=/pfad/ausgabe` setzen. Die Quellen liegen auch
unter `/usr/share/doc/ge-wine/speed/`. GE-Memory/Speedhack sind Linux-Funktionen.


## Duplikatfreie Logs ab 0.12.0

GE-Wine behält pro Datei nur das erste Auftreten einer Meldung, auch wenn sie
zwischen anderen Meldungen immer wieder auftaucht. Für den Vergleich werden
ANSI-Farbcodes und bekannte vorangestellte Zeitstempel ignoriert (Wine-Laufzeit
und ISO-Zeitstempel in eckigen Klammern). Bei erkannten Wine-Meldungen werden
auch die vorangestellten Prozess- und Thread-IDs ignoriert: derselbe Inhalt aus
mehreren Prozessen erscheint einmal. Schweregrad, Wine-Kanal, Adressen, Fehlercodes,
Parameter, Leerzeichen und unterschiedliche Ausgabekanäle bleiben unterscheidbar.
Prozess-IDs innerhalb des Meldungsinhalts oder strukturierter Ereignisse bleiben erhalten.
Die erste Originalzeile bleibt erhalten. Bei strukturierten GE-Wine-Ereignissen
wird nur das äußere `time`-Feld beim Vergleich ignoriert. Diagnose-Traces der
Wine-Kanäle `keyboard`, `dinput`, `event` und `x11drv` behalten dagegen Zeitpräfix
und Prozesskennung, damit echte wiederholte Eingabe-/Fokusereignisse nicht
verschwinden. `input.jsonl` verwendet dafür zusätzlich eine laufende Sequenznummer.

- `console.log` und `events.jsonl` werden bereits während der Aufzeichnung
  dedupliziert. Auch GUI und Terminal zeigen dieselbe Konsolenmeldung nur einmal.
- Proton-/DXVK-Dateien unter `calls/` werden beim Abschluss atomar kompaktiert.
  Noch offene Schreibzugriffe werden soweit über `/proc` erkennbar berücksichtigt;
  betroffene Dateien bleiben unverändert und stehen in `deduplication.pending`.
  Während des Spielbetriebs können externe Rohlogs deshalb zunächst weiter wachsen.
- `repetitions.jsonl` enthält je wiederholter Meldung genau einen
  Eintrag mit Quelldatei, Zeilennummer im kompakten Log, Gesamtanzahl sowie erstem
  und letztem Auftreten. Die Meldung wird darin nicht nochmals kopiert. Bei externen
  Dateien sind `first_seen`/`last_seen` Verarbeitungszeiten; originale Zeitpräfixe
  stehen in `first_runtime_timestamp`/`last_runtime_timestamp`, sofern vorhanden.
- `session.json` enthält unter `deduplication` Gesamtzahl, eindeutige Zeilen und
  unterdrückte Wiederholungen.
- `dedup.sqlite3` speichert Fingerabdrücke, Zähler und Dateistände auf der Platte.
  Ein auf 2048 Meldungen begrenzter Cache bündelt häufige Zähler-Updates.
  Dadurch wird keine mit jeder neuen Logzeile wachsende RAM-Liste benötigt.

Die Zwischenreihenfolge einzelner Wiederholungen wird zusammengefasst. Wer einen
Ablauf untersucht, kann weiterhin die ersten Originalmeldungen, unterschiedliche
Parameter sowie Häufigkeiten und Zeitspannen vergleichen. Nach harten Abbrüchen
können die letzten noch nicht gespeicherten Zähler fehlen.

Bereits vorhandene oder zunächst noch offene Dateien lassen sich später verarbeiten:

```bash
ge-wine --compact-logs "$HOME/.local/share/ge-wine/prefixes/icarus-vfun/logs/2026-11-07_12-00-00_123456_ab12cd34"
```

Den Beispielordner durch den tatsächlichen datierten Startordner ersetzen. Dieser
Befehl startet kein Spiel. Er verarbeitet unkomprimierte `.log`-Dateien und
`events.jsonl`, verändert keine Spiel-/Prefix-Dateien außerhalb dieses Logordners
und lässt Archive sowie Speedhack-Anforderungen unverändert. Aktive GE-Wine-
Aufzeichnungen werden abgelehnt. Gleichzeitige Kompaktierungen sind gesperrt.
Unveränderte, bereits kompaktierte Dateien werden nicht erneut gezählt. Eine
zwischenzeitlich ersetzte oder geänderte Datei wird als neue Dateigeneration
eingelesen; deren alte Wiederholungszähler werden dabei ersetzt.


## Laufende Wiederholungsübersicht ab 0.12.1

`repetitions.jsonl` wird bereits beim Start einer Aufzeichnung angelegt, zunächst
ggf. leer. Während der laufenden GE-Wine-Sitzung wird die Datei im 20-Sekunden-Takt
aktualisiert, auch wenn keine neuen Wiederholungen hinzukommen. Beim regulären
Abschluss erfolgt zusätzlich ein letzter Export. Der Speicherort bleibt der
datierte Startordner innerhalb von `<Prefix>/logs/`.

Jeder Export schreibt zunächst eine vollständige temporäre Datei, synchronisiert
sie und ersetzt dann atomar `repetitions.jsonl`. Ein SIGTERM/SIGKILL oder ein Absturz
des GE-Wine-Steuerprozesses lässt daher den letzten vollständig veröffentlichten
Zwischenstand zurück. Die seitdem neu aufgetretenen Meldungen sind darin noch
nicht enthalten. Nach dem Tod des Loggers erfolgen keine weiteren Aktualisierungen.

Auch Proton-/DXVK-Dateien werden während des Laufs inkrementell und ausschließlich
lesend ausgewertet. Bereits erfasste Zeilen werden nicht erneut gezählt; unvollständige
letzte Zeilen folgen erst nach ihrem Zeilenumbruch. Offene Rohdateien bleiben dabei
unverändert. Bei vielen bzw. sehr großen Dateien begrenzen 8 MiB und ungefähr zwei
Sekunden Lesezeit je Durchlauf die Zusatzlast; die Dateien kommen abwechselnd an
die Reihe. Dadurch können deren Live-Zähler nachlaufen. `live_indexing_pending`
zeigt noch nicht vollständig eingelesene Dateien, `live_indexing_errors` Lesefehler.
Beim Abschluss werden geschlossene Rohdateien weiterhin vollständig kompaktiert.

In `session.json` stehen unter `deduplication` jetzt auch `updated_at`,
`interval_seconds: 20` und der Zustand beim Export (`running`/`finished`).
Die tatsächliche Ausführung kann unter hoher System-/Datenträgerlast verzögert sein.
`line_reference: raw-live` in der Wiederholungsübersicht verweist auf die Zeile der
noch offenen Rohdatei. `line_reference: compact` verweist auf eine bereits
kompaktierte Datei, insbesondere die laufend gefilterte Konsole.


## macOS-Build ab 0.13.0

GitHub Actions baut zusätzlich eine native `GE-Wine.app` als DMG und ZIP für
Intel (`x86_64`) und Apple Silicon (`arm64`). Python/Tk und die Prozessbibliothek
sind enthalten. Wine für macOS wird beim ersten Start SHA256-geprüft nachgeladen.
Die Laufzeitquelle ist in `macos_runtime.json` festgelegt; die Archive von Linux-
GE-Proton werden auf dem Mac nicht verwendet.

Voraussetzungen und Unterschiede stehen in [README-macos.md](README-macos.md).
Die gewählte Intel-Wine-Laufzeit braucht auf Apple Silicon Rosetta 2 sowie unter
macOS GStreamer.framework über dessen regulären Installer. Die App ist nicht
notarisiert. Mac-Icarus-Prefixe sind getrennt; die Linux-GE10/GE11-Patches und
GE-Memory/Speedhack werden nicht als Mac-kompatibel ausgegeben. Die Linux-Ausgabe
behält ihre bisherigen Proton-Pins und Funktionen.


## Netzwerkverbindungen automatisch protokollieren

Mit `--network-log` oder dem GUI-Häkchen protokollieren neue Starts die beobachteten TCP-/UDP-Sockets der
der Sitzung bzw. dem Prefix zugeordneten Prozesse. Die Datei liegt unter
`<Prefix>/logs/<Datum_Uhrzeit_Sitzung>/network.jsonl`. Jeder Eintrag enthält
Zeitpunkt, Prozess-ID/Startkennung, Prozessnamen, Protokoll, lokale und entfernte
IP/Port sowie den beobachteten Verbindungszustand. Neue Verbindungen, Änderungen
und nicht mehr beobachtete Sockets werden erfasst; unveränderte Zustände erzeugen
keine weiteren Zeilen. Wiederkehrende identische Ereignisse fließen in die
20-sekündlich aktualisierte `repetitions.jsonl` ein.

Die Abfrage erfolgt einmal pro Sekunde, unter Linux über die eigenen `/proc`-
Socket-Deskriptoren und deren Netzwerk-Namensraum, unter macOS über psutil.
Es werden keine fremden Host-Verbindungen allein wegen ihrer IP oder ihres Ports
einer Instanz zugeschlagen. Bereits im Prefix laufende Prozesse können mehreren
Aufzeichnungen desselben Prefixes zugeordnet sein. Zugriffsfehler werden als
`network_coverage_error` erfasst. Die Einstellung und Grenzen stehen in
`session.json` unter `network_logging`.

Dies ist Verbindungsdiagnose, kein vollständiger Paketmitschnitt: kurzlebige
Sockets und einzelne unverbundene UDP-Ziele können zwischen Abfragen fehlen.
Es werden keine Paketinhalte, DNS-Abfragen, HTTP-Inhalte oder Byte-Zähler
mitgeschnitten und keine TLS-Verbindungen entschlüsselt. Es sind keine
Administratorrechte erforderlich. Für vollständige PCAP-Aufzeichnungen wäre
ein zusätzlicher Capture-Mechanismus mit geeigneten Berechtigungen erforderlich.

Abschalten: GUI-Häkchen „Netzwerkverbindungen protokollieren“ entfernen oder
`ge-wine --no-network-log /pfad/Programm.exe` verwenden. Desktop-Verknüpfungen
übernehmen diese Einstellung. Andere Logdateien bleiben aktiv.


## Eingabe, Fokus und sichere Logsicherung ab 0.15.0 (Linux/X11)

GE-Wine protokolliert standardmäßig in `input.jsonl`, ob ein Fenster der gestarteten
Sitzung bzw. des Prefixes den Tastaturfokus besitzt. Innerhalb dieser Fenster werden
alle 100 ms die Zustände von WASD, Pfeilen, Strg, Umschalt und Leertaste abgefragt.
Standardmäßig wird nur die Anzahl gedrückter Bewegungstasten gespeichert, kein
Text und keine konkreten Tastennamen. Außerhalb zugeordneter Fenster werden keine
Tastenzustände aufgezeichnet. PID-Startkennung und bei Steam-Runtimes `NSpid`
ordnen Fenster den beobachteten Prozessen zu; uneindeutige Zuordnungen werden verworfen.

Die Aufzeichnung hält Zustandswechsel statt unveränderter Wiederholungen fest.
`focus_lost` enthält die zuletzt beobachtete Anzahl gedrückter Bewegungstasten.
Zeitpunkt und fortlaufende Sequenz bleiben erhalten, auch bei wiederholten echten
Fokuswechseln. Kurze Tastendrücke/Fokuswechsel können zwischen Stichproben fehlen.
Das zeigt den X11-Tastenzustand, nicht den internen DirectInput-Puffer des Spiels.
Eine hängen gebliebene Eingabe lässt sich daraus nicht automatisch beweisen.

Wenn ein gestartetes Fenster den Fokus bekommt, minimiert sich die GE-Wine-GUI
auf Wunsch (standardmäßig eingeschaltet). Das vermeidet zusätzliche Interaktion
mit dem Launcherfenster. „Spiel fokussieren“ fordert über den normalen
EWMH-Fenstermanagerweg die Aktivierung eines sichtbaren zugeordneten Fensters an.
Der Fenstermanager kann dies ablehnen. Es werden keine Tasten simuliert, keine
Spielfunktionen gepatcht und keine Debugger angehängt. Eine garantierte Korrektur
des Icarus-Lauf-Bugs wird damit nicht behauptet.

„Lauf-Bug markieren“, „GameGuard (2) markieren“ und „Start OK markieren“ schreiben
Benutzermarkierungen mit Zeit und Sequenz in `input.jsonl`. Diese markieren den
Klick nach der Beobachtung, nicht den exakten Fehlerbeginn. Zum Anklicken kann ein
Fokuswechsel zum Launcher entstehen; dieser gehört dann ebenfalls zur Aufzeichnung.
Die Schaltfläche für GameGuard dokumentiert eine Beobachtung des Benutzers und
stellt keine automatische Erkennung der internen nProtect-Ursache dar.

Für einen gezielten Vergleich von fehlerhaftem und funktionierendem Start in der
GUI „Detaillierte Eingabediagnose“ aktivieren oder:

```bash
ge-wine --input-trace --profile icarus-online /pfad/VFUNLauncher.exe
```

Dies ergänzt `+dinput,+event,+keyboard,+x11drv` in den nativen Wine-Logs und konkrete
Bewegungstastennamen in `input.jsonl`. **Diese explizite Diagnoseoption kann auch
Texteingaben in den nativen Logs enthalten und erhebliche Datenmengen erzeugen.**
Sie ist standardmäßig aus. Native Wayland-Fenster und macOS-Fenster werden nicht
über diesen X11-Weg überwacht; unter XWayland gilt die Abdeckung nur für dessen
X11-Fenster. Fehlende Bibliotheken, Displayzugriff und andere Erfassungsfehler
stehen in `input_monitor_unavailable` und `session.json.input_logging` und verhindern
nicht den normalen Spielstart. Die GUI läuft vollständig auf dem Tk-Hauptthread.

„Logs sichern …“ exportiert die aktuelle bzw. zuletzt gestartete Aufzeichnung als
ZIP. Das funktioniert auch während des Spielbetriebs, ohne den Prozess zu stoppen.
Die SQLite-Datenbank wird per SQLite-Backup-API konsistent gesichert, nicht als
laufend beschriebene Rohdatei kopiert. Für beendete und laufende Logordner auch per CLI:

```bash
ge-wine --export-logs /pfad/zum/datierten/logordner --output "$HOME/icarus-diagnose.zip"
```

Das ZIP enthält `export.json` mit dem Aufnahmezustand und den Dateiumfängen.
Textdateien werden jeweils bis zu ihrer beim Öffnen beobachteten Größe kopiert;
eine unvollständige letzte Logzeile wird gekennzeichnet. Die verschiedenen Dateien
bilden keinen einzigen atomaren Gesamtzeitpunkt. Symlinks und die rohe laufende
SQLite-Datei werden nicht übernommen. Ein bereits beschädigter Datenbankabzug kann
dadurch nicht repariert werden. Die Sicherung wird erst nach vollständiger Erstellung
atomar an den gewählten Zielpfad geschrieben und hat Modus 0600.

Die 20-sekündliche Aktualisierung von `repetitions.jsonl` bleibt aktiv. UMU läuft
standardmäßig mit `info` statt `debug`, wodurch keine pauschale Umgebungsvariablen-
Auflistung des Backends mehr angefordert wird. Explizites `UMU_LOG=debug` bleibt
möglich. Spiel-/Wine-Ausgaben können weiterhin sensible Befehlsargumente enthalten.


### Automatischer Spielfokus ab 0.15.1

GUI, CLI und Desktop-Verknüpfungen fordern standardmäßig den Fokus für neu
sichtbare Fenster der gestarteten Sitzung an. Auch beim Übergang vom Launcher
zu einem neuen Spielprozess erfolgt eine einmalige Anforderung. Gleichzeitig
auftauchende Hilfsfenster werden zusammengefasst; bereits laufende Prozesse aus
demselben Prefix lösen keine automatische Aktivierung aus. Nach einem späteren
Alt-Tab-Wechsel wird der Fokus nicht ständig zurückgeholt. Der Fenstermanager
entscheidet über die Anforderung; ihre tatsächliche Wirkung ist keine Garantie.
Automatische Anforderungen stehen als `focus_request` mit `source: automatic_start`
in `input.jsonl`; die Einstellung steht unter `auto_focus` in `session.json`.

Abschalten über „Beim Start Spielfenster fokussieren“ oder:

```bash
ge-wine --no-auto-focus /pfad/Programm.exe
```

Ohne diesen Schalter ist keine zusätzliche CLI-Option nötig. Die manuelle
Schaltfläche „Spiel fokussieren“ bleibt unabhängig davon verfügbar.


## Fokuskorrektur und Spiel-Overlay ab 0.16.0 (Linux/X11)

Wegen des gemeldeten stärkeren Lauf-Bugs wird die Fokuspolitik von 0.15 geändert.
Die frühere Aktivierung neu auftauchender Hilfsprozesse und das standardmäßige
Minimieren des Launchers sind mögliche Verstärker, keine nachgewiesene Ursache.

- Automatischer Fokus bleibt auch für CLI-Starts eingeschaltet, fordert aber nur
  eine vorsichtige Übergabe an ein tatsächliches EXE-Spielfenster pro Sitzung an.
  Bekannte VFUN-/Icarus-Launcher, CEF-Unterprozesse, Wine-Dienste und GameGuard-
  Helfer lösen diese Übergabe nicht aus. Ist das Spiel bereits fokussiert, wird
  gar keine Aktivierungsnachricht gesendet.
- Solange eine Taste gedrückt ist, erfolgt kein automatischer Fokuswechsel.
  Erst nach mindestens 300 ms ohne gedrückte Tasten darf eine Übergabe stattfinden.
  Der Vordergrund muss zum Launcher bzw. zum ursprünglichen Startfenster gehören;
  nach einem Wechsel zu einer fremden Anwendung wird die Übergabe übersprungen.
- Automatisches Minimieren von GE-Wine ist ab 0.17 standardmäßig **an**. Es
  erfolgt nur beim tatsächlichen Spielfokus, nicht
  beim Fokus eines Hilfsfensters. Manuelles „Spiel fokussieren“ bevorzugt ebenfalls
  ein Spielfenster vor Hilfsfenstern. Der Fenstermanager entscheidet weiterhin.

Standardmäßig erscheint im fokussierten Spiel oben mittig eine kompakte Leiste (ab 0.20: 294 × 28 Pixel, einschließlich Schließen):
**Spiel okay · Laufbug · Gamehack detected**. Sie folgt Position und Größe des
Spielfensters und bleibt ab 0.20 auch bei Fokuswechseln sichtbar. Die Buttons schreiben
`working`, `input-bug` bzw. `gameguard-2` als `user_marker` mit `source: overlay_button`
in `input.jsonl`. Zusätzlich stehen Spiel-PID, Fensterkennung und Tastaturfokus
vor/nach dem Klick darin. Die Markierung dokumentiert die Benutzerbeobachtung;
sie erkennt weder einen Spielbug noch die interne nProtect-Ursache automatisch.

Die Leiste ist ein externes X11-Fenster mit `override_redirect` und ausgeschaltetem
InputHint. Sie fordert keinen Tastaturfokus an, verwendet keine Tastatur-/Mausgrabs
und sendet keine künstlichen Spieltasten. Es wird keine Bibliothek ins Spiel
injiziert. Der native X11-Test prüft alle drei Klicks bei gehaltener Vorwärts-Taste
und den anschließenden Tastatur-KeyUp im unverändert fokussierten Spielfenster.
Die Sichtbarkeit bzw. Klickbarkeit im realen Icarus und die nProtect-Kompatibilität
sind damit noch nicht bestätigt; native Tests verwenden lokale X11-Testfenster.

Bei exklusivem Vollbild kann der Compositor die externe Leiste verdecken; dafür
gegebenenfalls randlosen Fenstermodus nutzen. Wenn das Spiel den Mauszeiger
gefangen hält, sind die Buttons erst nach Freigabe des Cursors anklickbar. Die Leiste
erzwingt keine Freigabe von Spieleingaben. Native Wayland-/macOS-Fenster werden
weiterhin nicht unterstützt. Die Diagnoseknöpfe im GE-Wine-Fenster bleiben als
Alternative erhalten.

Abschalten über „Markierungs-Overlay im Spiel anzeigen“ oder:

```bash
ge-wine --no-overlay /pfad/Spiel.exe
```

Das Overlay funktioniert auch bei CLI- und Desktop-Starts. `--no-auto-focus` schaltet
weiterhin die automatische Übergabe aus; die Leiste benötigt diese Übergabe nicht.
`session.json` enthält Overlay-Verfügbarkeit und Fokuspolitik. `overlay_ready` bzw.
`overlay_unavailable`, `game_focus_gained` und `game_focus_lost` ergänzen die
zeitliche Diagnose in `input.jsonl`. Bei Eingabefehlern einen frischen Spielprozess
ohne GE-Memory/Speedhack vergleichen und die Fehler über die Leiste markieren.
Eine gesicherte Behebung des Icarus-Lauf-Bugs wird mit dieser Änderung nicht behauptet.


## Standards und sparsamere Aufzeichnung ab 0.17.0

Gemäß der GUI-Auswahl sind Markierungs-Overlay, automatischer Spielfokus,
Minimieren des eigenen GE-Wine-Fensters bei Spielfokus sowie die Icarus-
Voraussetzungen standardmäßig aktiv. Das gilt auch beim CLI-Start; ein Terminal
wird dabei nicht minimiert. Alle übrigen gezeigten Optionen bleiben aus,
insbesondere Netzwerkaufzeichnung und volle API-Traces. `--keep-launcher-visible`
verhindert das Minimieren, `--network-log` aktiviert die Socket-Aufzeichnung.
Phoenix bleibt auf GE-Proton10-34, Online/VFUN auf GE-Proton11-11.

Bei aktivierten API-Traces bleiben erkannte Wine-Relay-/Snoop-Aufrufe samt
Wiederholungen und Zeitstempeln vollständig in den erfassten Rohlogs erhalten.
Konsolenausgaben dieser Aufrufe stehen separat in `api-console.log`, native
Proton-Traces weiterhin unter `calls/`. Pro API-Aufruf wird kein eigener
SQLite-Datensatz mehr erzeugt. Die GUI zeigt nur die ersten acht Aufrufe und
danach höchstens eine Zusammenfassung pro Sekunde; andere Meldungen bleiben
sichtbar. Die laufende Verarbeitung nativer Trace-Dateien bekommt ein kleineres
Zeitbudget. Damit sinken Verwaltungs- und Anzeigekosten; Wine-Relay selbst kann
weiterhin erheblich bremsen und große Dateien erzeugen. Das erfasst nicht alle
möglichen Betriebssystem-APIs. Der Konsolenpuffer wird etwa sekündlich geleert;
bei hartem Prozessabbruch kann der letzte ungeflushte Teil fehlen.

Beim Start und Abschluss einer Aufzeichnung räumt GE-Wine automatisch den
`logs`-Ordner dieses Prefixes auf: Die fünf neuesten abgeschlossenen Sitzungen
bleiben erhalten, ältere erkannte Sitzungen werden gelöscht. Aktuelle, gesperrte,
noch beschriebene oder unvollständig abgeschlossene Aufzeichnungen sowie fremde
Ordner und symbolische Links werden geschützt. Deshalb können mehr als fünf
Ordner übrig bleiben. ZIP-Exporte werden nicht entfernt. Manuell auslösen:

```bash
ge-wine --clean-logs "$HOME/.local/share/ge-wine/prefixes/icarus-vfun"
```


## Diagnose-Overlay und Icarus-Prüfung ab 0.20.0 (Linux/X11)

Die Leiste blendet sich beim Wechsel zu einem GameGuard-/Fehlerdialog nicht mehr
weg. Sie bleibt standardmäßig angeheftet, auch beim Alt-Tab zu anderen Anwendungen,
und hebt ausschließlich ihr eigenes Fenster alle 250 ms nach oben. Der
Tastaturfokus wird weder angefordert noch erzwungen. Modale Fenster ohne eigene
PID können über `WM_TRANSIENT_FOR` einem bekannten Sitzungsfenster zugeordnet
werden und gelten als Hilfsfenster, nicht als neues Spielfenster. Ein kleines
**X** blendet die Leiste für diese Sitzung aus. Die GUI-Option „Overlay auch bei
Fokuswechsel / Fehlerdialogen sichtbar halten“ ist standardmäßig aktiv, auch bei
CLI-/Desktop-Starts. Wer die bisherige Sichtbarkeit nur im Sitzungskontext möchte:

```bash
ge-wine --overlay-follow-focus /pfad/Spiel.exe
```

Nach dem Zerstören des Spielfensters bleiben die Buttons an der letzten Position
bedienbar. Beim regulären Sitzungsabschluss nach einem sichtbaren Spielfenster
startet eine unabhängige Diagnoseleiste für höchstens **120 Sekunden**, auch wenn
der Startbefehl schon zurückgekehrt oder die GE-Wine-GUI geschlossen ist. Sie
verschwindet per X, Zeitablauf oder `ge-wine --kill-all`. Das ist ein eigener,
registrierter Diagnoseprozess, kein Zugriff auf den Speicher des Spiels und
keine Injektion in GameGuard. Bei einem harten Abbruch des gesamten GE-Wine-
Controllers vor dessen Aufräumen kann diese nachträgliche Leiste nicht mehr
starten. Ein eingefrorener/abgestürzter X-Server verhindert ebenfalls ihre Bedienung.

Markierungen nach Aufzeichnungsende stehen in **`postmortem.jsonl`** im selben
datierten Logordner. `after_session_end: true`, Beobachtungszeit und Kontext
unterscheiden sie vom exakten Absturzzeitpunkt. Die abgeschlossene `input.jsonl`
wird nicht verändert. Index, Wiederholungsübersicht und Sitzungsmetadaten werden
nach jeder Markierung ergänzt; Exporte enthalten auch diese Datei. Die GUI-
Diagnoseknöpfe funktionieren ebenfalls für die zuletzt abgeschlossene Sitzung.
Die noch offene Diagnoseleiste schützt ihren Logordner vor automatischer Löschung.
Ein roter Rand nach einem Klick bedeutet, dass die Markierung nicht gespeichert
werden konnte, beispielsweise während einer anderen Bearbeitung des Indexes;
den Klick danach wiederholen.

`input.jsonl` enthält zusätzlich `owned_window_opened` und `owned_window_closed`
für Fenster dieser Instanz, mit PID-Startkennung, Rolle und beim Öffnen Titel,
Fensterklasse und Größe. Unveränderte Fenster erzeugen keine weiteren Meldungen.
Das liest keine fremden Fenstertexte oder Dialoginhalte und identifiziert nicht
die interne Ursache einer GameGuard-Meldung. Verschwundene Fenster beenden die
Fokusdiagnose nicht mehr automatisch.

Für Icarus wird nach bestätigter automatischer VC++-/Compiler-Einrichtung
`d3dcompiler_43=n,b` in den DLL-Overrides gesichert: nativ zuerst, Wine als
Fallback. Andere DLL-Overrides bleiben erhalten. `--no-prerequisites` überspringt
auch diese zusätzliche Einrichtung. Es werden keine pauschalen Render-/ASLR-
Änderungen und keine Änderungen an GameGuard vorgenommen. Die Versionsbindung
bleibt Phoenix **GE-Proton10-34**, Online/VFUN **GE-Proton11-11**.

Über **„Icarus-Prefix prüfen“** oder folgenden Befehl lassen sich fehlende
VC++-Einträge und native Compiler-DLLs für beide Architekturen prüfen:

```bash
ge-wine --check-icarus "$HOME/.local/share/ge-wine/prefixes/icarus-vfun"
```

Die Prüfung ist rein lesend und benötigt keine GitHub-Freigabe. Sie berücksichtigt
auch Proton-Prefixe mit `pfx/drive_c`, prüft PE-Header und erkennt Wine-Builtin-DLLs.
Exitcode 0 bedeutet, dass die geprüften Dateien/Einträge vorhanden sind, nicht dass
der Grafiktreiber oder GameGuard unterstützt wird. Die neuen Overlay-/Dialogtests
verwenden lokale X11-Fenster; ein Lauf im tatsächlichen Icarus wurde hier nicht
validiert. Exklusives Vollbild oder ein aktiver exklusiver Mausgrab können die
Leiste weiterhin verdecken bzw. blockieren; dann randlosen Fenstermodus verwenden
oder über die GE-Wine-GUI markieren. Die Leiste hebt keine Mausgrabs des Spiels auf.
