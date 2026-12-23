# streamdeck-linux-gui (persönlicher Fork)

[English](README.md) · **Deutsch**

Eine Bedienoberfläche für das Elgato Stream Deck unter Linux, mit zusätzlichen Funktionen für Skripte, zum Blättern und für KI-Assistenten.

> [!IMPORTANT]
> **Das ist ein Fork von [streamdeck-linux-gui](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui).** Er gehört nicht zum Originalprojekt. Danke an alle, die daran gearbeitet haben. Dieser Fork baut auf ihrer Arbeit auf.
>
> **Dieser Fork wird mit KI entwickelt.** Die Änderungen gegenüber dem Original schreibt eine KI (Claude Code).
>
> **Er ist aus persönlichem Bedarf entstanden.** Es gibt keinen Support, keinen Fahrplan und kein Versprechen, dass er für andere taugt. Wer das stabile Original sucht, nimmt bitte [streamdeck-linux-gui](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui).

![Das Hauptfenster mit einer Beispielbelegung](docs/art/fork-window.png)

Das Original ist [im Wartungsmodus](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui/discussions/203) und nimmt keine neuen Funktionen an. Als Alternativen empfiehlt es [StreamController](https://github.com/StreamController/StreamController) und [OpenDeck](https://github.com/nekename/OpenDeck).

## Was es kann

Aus dem Original:

* Tasten mit Icon, Text oder beidem, auch mit animierten GIFs
* Befehle starten, Tastenkürzel drücken und Text schreiben
* Mehrere Seiten, mehrere Zustände je Taste und mehrere Stream Decks
* Helligkeit ändern und die Anzeige automatisch abdunkeln
* Konfiguration exportieren und importieren

Neu in diesem Fork:

* Farben, Schriftgröße und Textausrichtung über die Kommandozeile setzen
* Viele Tasten mit einem Befehl ändern
* Werte von Tasten und Seiten auslesen und auf jeden Befehl eine Antwort bekommen
* Tasten für die nächste Seite, die vorige Seite und zurück
* Seitenzahlen im Text einer Taste
* Tasten verschieben, kopieren und leeren, mit Rückgängig
* Eine Seite als Bild speichern, auch wenn sie gerade nicht zu sehen ist
* Das Display per Taste ausschalten
* Kurze Texte und farbige Striche auf Tasten zeigen, zum Beispiel für Zähler und laufende Programme
* KI-Assistenten mit den Tasten arbeiten lassen, über einen [MCP-Server](#mcp-server-für-ki-assistenten)

## Installation

Diese Schritte installieren den Fork. PyPI, das AUR und die Pakete der Distributionen enthalten das Original. Entferne es vorher, weil beide dieselben Namen verwenden.

1. Installiere `git`, [pipx](https://pipx.pypa.io/) und die Bibliothek `hidapi` über deine Paketverwaltung. Nötig ist Python 3.10 bis 3.14.

2. Erlaube den Zugriff auf das Stream Deck:

   ```bash
   sudo curl -o /etc/udev/rules.d/60-streamdeck.rules https://raw.githubusercontent.com/hnsstrk/streamdeck-linux-gui-fork/fork/udev/60-streamdeck.rules
   sudo udevadm control --reload
   sudo udevadm trigger
   ```

3. Installiere das Programm und starte es:

   ```bash
   pipx install "git+https://github.com/hnsstrk/streamdeck-linux-gui-fork@v4.1.5+fork.5"
   streamdeck
   ```

`streamdeck -n` startet es ohne Fenster. Für den Start bei der Anmeldung richtest du einen [systemd-Dienst](docs/installation/systemd.md) ein (Anleitung auf Englisch).

Der MCP-Server ist optional und braucht [ein weiteres Paket](#mcp-server-für-ki-assistenten).

Dieser Fork läuft unter Arch Linux mit KDE Plasma. Andere Distributionen sind nicht getestet.

## Was in diesem Fork anders ist

Grundlage ist Version 4.1.5 des Originals. Die Änderungen jeder Version stehen im [Changelog](CHANGELOG.md#changes-in-this-fork) (auf Englisch).

### Seitenaktion

Die Einstellung „Page action“ legt fest, wie eine Taste die Seite wechselt:

* **Go to page**: öffnet die Seite, die unter „Switch Page“ steht, wie im Original.
* **Next page** und **Previous page**: blättern durch alle Seiten, auf denen eine Taste mit einer dieser beiden Aktionen liegt. Nach der letzten Seite kommt wieder die erste. Seiten ohne eine solche Taste werden übersprungen und eignen sich deshalb als Unterseiten.
* **Back**: kehrt zu der Seite zurück, von der aus eine Unterseite geöffnet wurde, auch über mehrere Ebenen. Der Rückweg wird nicht gespeichert, und wer im Fenster eine Seite auswählt, löscht ihn. Ohne Rückweg öffnet die Taste die Seite unter „Switch Page“. Gibt es die nicht, öffnet sie die erste Seite, durch die geblättert wird. Fehlt auch die, bleibt die Seite stehen und es erscheint eine Warnung.

### Seitenzahlen im Text einer Taste

`{page}` und `{pages}` im Text einer Taste werden durch die Seitenzahl und die Anzahl der Seiten ersetzt, zum Beispiel `{page}/{pages}`. Auf Seiten mit einer Taste für die nächste oder vorige Seite zählen nur solche Seiten. Auf allen anderen zählen alle.

### Befehle

![Eine Seite mit Farben, Texten und Seitenzahl, gesetzt über Befehle](docs/art/fork-deck.png)

`streamdeckc` kennt diese zusätzlichen Befehle:

```bash
# Hintergrundfarbe und Schriftfarbe, als #rrggbb
streamdeckc --action SET_BACKGROUND_COLOR --page 0 --button 3 --color "#8b1a1a"
streamdeckc --action SET_FONT_COLOR --page 0 --button 3 --color "#ffffff"

# Schriftgröße, von 6 bis 72
streamdeckc --action SET_FONT_SIZE --page 0 --button 3 --size 18

# Waagerechte Textausrichtung: left, center oder right
streamdeckc --action SET_HORIZONTAL_ALIGNMENT --page 0 --button 3 --alignment left

# Seitenaktion einer Taste: goto, next, previous oder back
streamdeckc --action SET_SWITCH_PAGE_ACTION --page 0 --button 7 --page-action next

# Die Seite wechseln wie eine Taste mit dieser Seitenaktion
streamdeckc --action NEXT_PAGE
streamdeckc --action PREVIOUS_PAGE
streamdeckc --action BACK

# Die Werte einer Taste oder einer ganzen Seite als JSON ausgeben
streamdeckc --action GET_BUTTON --page 0 --button 3
streamdeckc --action GET_PAGE --page 0
```

Seiten und Tasten werden ab 0 gezählt. Nur der Wert `switch_page` zählt ab 1, wie „Switch Page“ im Fenster, und 0 heißt, dass er nicht gesetzt ist. Ohne `--page` gilt die aktive Seite. Änderungen werden in der Konfiguration gespeichert und betreffen den aktuellen Zustand einer Taste.

`GET_PAGE` liefert auch die aktive Seite (`current_page`), die vorhandenen Seiten (`pages`) und die Seiten, durch die geblättert wird (`page_cycle`).

`SET_BUTTONS` ändert viele Tasten auf einmal. Der Befehl liest eine JSON-Liste von der Standardeingabe:

```bash
streamdeckc --action SET_BUTTONS <<'EOF'
[
  {"page": 0, "button": 3, "text": "Mail", "background_color": "#8b1a1a", "font_size": 18},
  {"page": 0, "button": 4, "text": "Musik", "switch_page": 2}
]
EOF
```

Jeder Eintrag braucht `button`. Ohne `page` gilt die aktive Seite. Felder, die in einem Eintrag fehlen, bleiben unverändert. Diese Felder lassen sich setzen:

| Feld | Wert |
|---|---|
| `text`, `command`, `write` | Text |
| `keys` | zu drückende Tasten, zum Beispiel `ctrl+alt+t` |
| `brightness_change` | -100 bis 100, oder 0 für keine Änderung |
| `switch_state` | Nummer eines vorhandenen Zustands, ab 1 gezählt, oder 0 für keinen |
| `icon` | Pfad einer vorhandenen Datei |
| `background_color`, `font_color` | `#rrggbb` |
| `font_size` | 6 bis 72, oder 0 für den Standard |
| `text_vertical_align` | `top`, `middle-top`, `middle`, `middle-bottom` oder `bottom` |
| `text_horizontal_align` | `left`, `center` oder `right` |
| `switch_page` | Nummer einer vorhandenen Seite, ab 1 gezählt, oder 0 für keine |
| `switch_page_action` | `next`, `previous` oder `back`; leer für „Go to page“ |

Das optionale Feld `state` wählt den Zustand der Taste, ab 0 gezählt. Ein leerer Text setzt ein Textfeld zurück. Zuerst werden alle Einträge geprüft. Ist einer davon ungültig, ändert sich keine Taste.

### Tasten verschieben, abbilden und drücken

```bash
# Ganze Tasten verschieben, auch auf andere Seiten. Liest eine JSON-Liste von der Standardeingabe
streamdeckc --action MOVE_BUTTONS <<'EOF'
[
  {"from": {"page": 0, "button": 3}, "to": {"page": 2, "button": 5}},
  {"from": {"page": 0, "button": 4}, "to": {"page": 0, "button": 6}, "swap": true}
]
EOF

# Ein Bild einer Seite speichern, mit --button das einer Taste. Die Seite muss nicht angezeigt sein
streamdeckc --action GET_IMAGE --page 2 --output seite.png

# Dasselbe tun wie ein Tastendruck
streamdeckc --action PRESS_BUTTON --page 0 --button 3
```

Die Tasten werden der Reihe nach verschoben. Das Ziel muss leer sein, außer mit `swap`: Dann tauschen beide Tasten den Platz. Ist ein Eintrag ungültig, wird keine Taste verschoben. Tasten, die eine Seite öffnen, öffnen danach weiter dieselbe Seitennummer.

### Kopieren, leeren und rückgängig machen

```bash
# Ganze Tasten kopieren. Ohne overwrite muss das Ziel leer sein
streamdeckc --action COPY_BUTTONS <<'EOF'
[{"from": {"page": 0, "button": 3}, "to": {"page": 2, "button": 5}, "overwrite": true}]
EOF

# Tasten leeren. --undoable merkt sich die Änderung
streamdeckc --action CLEAR_BUTTONS --undoable <<'EOF'
[{"page": 2, "button": 5}]
EOF

# Die letzte Änderung zurücknehmen, die mit --undoable geschickt wurde
streamdeckc --action UNDO

# Eine Seite anlegen oder eine leere löschen. --force löscht auch eine Seite mit Tasten
streamdeckc --action ADD_PAGE
streamdeckc --action REMOVE_PAGE --page 3

# Einer Taste einen Zustand hinzufügen oder wegnehmen
streamdeckc --action ADD_BUTTON_STATE --page 0 --button 3
streamdeckc --action REMOVE_BUTTON_STATE --page 0 --button 3 --state 1
```

`--undoable` funktioniert mit allen Befehlen in diesem Abschnitt und mit `SET_BUTTONS`, `MOVE_BUTTONS` und `SET_STATE`. Das Programm merkt sich bis zu 20 Änderungen, bis es beendet wird. `UNDO` tut nichts, wenn eine der Tasten seitdem anderweitig geändert wurde, außer mit `--force`.

### Schlafen, Badges und Markierungen

```bash
# Das Display aus- und wieder einschalten. Auch der nächste Tastendruck schaltet es ein und tut sonst nichts
streamdeckc --action SLEEP
streamdeckc --action WAKE

# Kurze Texte in der Ecke von Tasten zeigen, zum Beispiel Zähler. --toggle entfernt sie, wenn es welche gibt
streamdeckc --action SET_BADGES --toggle <<'EOF'
[{"page": 0, "button": 3, "text": "12"}, {"page": 0, "button": 4, "text": "7"}]
EOF

# Farbigen Strich am linken Rand von Tasten zeigen, zum Beispiel für laufende Programme
streamdeckc --action SET_MARKS <<'EOF'
[{"page": 0, "button": 3, "color": "#4ade80"}]
EOF
```

Mit `streamdeckc --action SLEEP` als Kommando wird eine Taste zur Schlaftaste. Für heller und dunkler gibt es im Original schon „Change Brightness“.

Jedes `SET_BADGES` ersetzt alle Badges, jedes `SET_MARKS` alle Striche, und eine leere Liste entfernt sie. Ein Badge hat 1 bis 6 Zeichen. Badges und Striche werden über die Taste gezeichnet, ändern sie nicht, stören einander nicht und sind nach einem Neustart weg.

### MCP-Server für KI-Assistenten

Mit dem optionalen Programm `streamdeck-linux-gui-mcp` können KI-Assistenten, die das [Model Context Protocol](https://modelcontextprotocol.io) beherrschen, mit den Tasten des laufenden Programms arbeiten. Es braucht Python 3.11 oder neuer und das Paket `mcp`. Ein Beispiel mit pipx und Claude Code:

```bash
pipx inject streamdeck-linux-gui "mcp>=2.4,<3"
claude mcp add streamdeck -- "$(pipx environment --value PIPX_LOCAL_VENVS)/streamdeck-linux-gui/bin/streamdeck-linux-gui-mcp"
```

| Werkzeug | Was es tut |
|---|---|
| `get_page`, `get_button`, `find_buttons` | eine Seite oder alle Zustände einer Taste lesen oder alle Seiten durchsuchen |
| `render_page` | liefert ein Bild einer Seite oder einer Taste |
| `set_appearance` | ändert Text, Icon, Farben, Schriftgröße und Ausrichtung |
| `move_buttons`, `copy_buttons`, `clear_buttons` | verschieben, kopieren und leeren Tasten, auch auf anderen Seiten |
| `undo` | nimmt die letzten Änderungen zurück, die über den Server kamen |
| `add_page`, `remove_page` | legen Seiten an und löschen sie |
| `add_button_state`, `remove_button_state`, `show_button_state` | für Tasten mit mehreren Zuständen |
| `set_brightness`, `sleep`, `set_badges` | Helligkeit, Display aus, Badges |
| `show_page` | zeigt eine Seite auf dem Stream Deck an |
| `set_action` | ändert, was eine Taste tut (Kommando, Tastenkürzel, Text, Seite, Zustand, Helligkeit), nur mit `--allow-actions` |
| `press_button` | drückt eine Taste, nur mit `--allow-press` |

Die letzten beiden können jedes Programm starten und sind deshalb ohne diese Optionen aus. Beide brauchen das aktuelle Kommando der Taste und tun nichts, wenn es ein anderes ist. Außerdem bitten sie den Client, jeden Aufruf bestätigen zu lassen; ob das geschieht, entscheidet der Client. Der Assistent sieht Texte und Kommandos deiner Tasten, Passwörter gehören also nicht hinein.

### Antwort und Exit-Code

Normalerweise schickt `streamdeckc` den Befehl nur ab und meldet nicht, ob er geklappt hat. Mit `--reply` wartet es, gibt die Antwort als JSON aus und endet mit 1, wenn der Befehl gescheitert ist. Befehle, die etwas zurückgeben oder mehrere Tasten ändern, machen das immer.

```bash
streamdeckc --action SET_TEXT --page 0 --button 3 --text "Mail" --reply
```

Fehlt eine nötige Option wie `--button`, gibt `streamdeckc` einen Fehler aus und schickt nichts ab, endet aber trotzdem mit 0.

### Socket

Skripte können Befehle auch direkt an den Unix-Socket `streamdeck_ui.sock` schicken. Er liegt im Verzeichnis für temporäre Dateien, meist `/tmp`. Eine Nachricht besteht aus einer Länge von 4 Byte (Little Endian) und so vielen Bytes JSON. Jede Verbindung nimmt einen Befehl an. Mit `"reply": true` kommt die Antwort im selben Format zurück: `"ok": true` und das Ergebnis, oder `"ok": false` und ein `error`.

```python
import json, os, socket, tempfile

command = {"command": "get_button", "page": 0, "button": 3, "reply": True}

with socket.socket(socket.AF_UNIX) as sock:
    sock.connect(os.path.join(tempfile.gettempdir(), "streamdeck_ui.sock"))
    data = json.dumps(command).encode()
    sock.sendall(len(data).to_bytes(4, "little") + data)
    with sock.makefile("rb") as stream:
        size = int.from_bytes(stream.read(4), "little")
        print(json.loads(stream.read(size)))
```

Befehlsnamen schreibt man hier klein. Bei `set_buttons` steht die Liste im Feld `buttons`, bei `move_buttons` in `moves`, bei `copy_buttons` in `copies`, bei `clear_buttons` in `buttons`, bei `set_badges` in `badges` und bei `set_marks` in `marks`. Die Optionen `undoable`, `toggle` und `force` sind Felder mit dem Wert `true`. `get_image` liefert die PNG-Datei im Feld `image`, kodiert als Base64. `press_button` nimmt zusätzlich `expected_command` an und tut nichts, wenn die Taste ein anderes Kommando hat. Die Befehle, die es schon im Original gibt, und die für Farben und Schriftgröße brauchen außerdem das Feld `deck`, und `page`, wenn sie eine Taste ändern. Beide dürfen `null` sein.

#### Ansichten

`show_view` legt fertige Bilder über die aktuelle Seite, zum Beispiel um den Zustand eines Programms zu zeigen. Keine Seite wird geändert oder gespeichert. Jeder Eintrag in `buttons` hat die Felder `button` und `image` (eine PNG-Datei, kodiert als Base64), dazu auf Wunsch `command` und `close`. Mit `"close": true` schließt ein Tastendruck die Ansicht zugleich. Tasten ohne Eintrag bleiben schwarz und tun nichts.

Die Ansicht schließt mit `hide_view`, bei einem Seitenwechsel oder nach `timeout` Sekunden (Vorgabe 10). Wer sie offen halten oder ändern will, sendet sie vorher noch einmal mit `"renew": true`. Dann werden nur geänderte Tasten neu gezeichnet, und eine am Stream Deck geschlossene Ansicht bleibt zu; die Antwort lautet dann `"open": false`. Beide Befehle gibt es nur am Socket.

### Verträglichkeit mit dem Original

Das Python-Paket, die Befehle (`streamdeck`, `streamdeckc`) und die Konfigurationsdatei heißen wie im Original. Installiere deshalb nur eines von beiden. Die Version dieses Forks endet auf `+fork.N`.

Die Konfigurationsdatei hat dieselbe Formatversion wie im Original. Das einzige neue Feld, `switch_page_action`, wird nur geschrieben, wenn es gesetzt ist. Das Original beachtet es nicht, verwendet stattdessen `switch_page` und lässt das Feld beim Speichern weg.

## Hilfe

* [Befehle, Tasten und Text eingeben](docs/index.md#help) (auf Englisch)
* [Fehlersuche](docs/troubleshooting.md) (auf Englisch)
* Wenn **Press Keys** oder **Write Text** nichts tut, prüfe den Zugriff auf `uinput`. Die udev-Regeln aus der Installation erlauben ihn.
* Skripte brauchen eine erste Zeile wie `#!/bin/bash`.
* Wird das Stream Deck nicht gefunden, stecke es aus und wieder ein oder nimm einen anderen USB-Anschluss.

Bitte melde Probleme mit diesem Fork nicht beim Originalprojekt.

## Lizenz

[MIT](LICENSE), wie das Original.
