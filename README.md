# HP3458A_FRAM_Writer – HP 3458A kalibrációs RAM visszaállító

Raspberry Pi Pico + MicroPython alapú eszköz a HP 3458A digitális multiméter
kalibrációs adatait tároló FM18W08 párhuzamos F-RAM chip programozásához.
A program lehetővé teszi a CAL RAM tartalom visszaírását közvetlenül az adapterbe
beforrasztott FRAM chipen keresztül, megkerülve a műszer GPIB interfészét.

![Program](picute1.png)

![Hardver összeállítás](picture2.jpg)

## Háttér

A HP 3458A a kalibrációs konstansokat egy DS1220 típusú NVRAM chipben tárolja.
Az FM18W08 F-RAM ennek közvetlen helyettesítője, de párhuzamos buszon keresztül
érhető el. Ez a program Raspberry Pi Pico-t használ vezérlőként, amely
MicroPython alatt közvetlenül hajtja a cím-, adat- és vezérlővonalakat.

> **⚠ Figyelem:** A `test yes` és `blank yes` parancsok destruktívak —
> felülírják a FRAM tartalmát. Kalibrációs adatok esetén először futtasd a
> `dump` parancsot!

## Hardver

| Komponens | Leírás |
|-----------|--------|
| Raspberry Pi Pico | MicroPython vezérlő |
| FM18W08 F-RAM | 256 Kbit (32K×8), csak az alsó 2K×8 tartomány érhető el (A11–A14 → GND) |
| Tápellátás | 3,3 V a Pico 3V3 kimenetéről |

Az FM18W08 A11, A12, A13, A14 lábai hardveresen GND-re kötöttek,
így a program csak a `0x0000–0x07FF` (2048 bájt) tartományt éri el —
ez pontosan megfelel a DS1220 NVRAM kapacitásának.

## Pin kiosztás

| Jel | FM18W08 pin | Pico GP |
|-----|-------------|---------|
| A0–A10 | 10, 9, 8, 7, 6, 5, 4, 3, 21, 25, 24 | GP0–GP10 |
| DQ0–DQ7 | 11–13, 15–19 | GP11–GP18 |
| /CE | 20 | GP19 + 10 kΩ felhúzó |
| /OE | 22 | GP20 |
| /WE | 27 | GP21 + 10 kΩ felhúzó |
| A11, A12, A13, A14 | 23, 2, 26, 1 | GND |

## Parancsok

| Parancs | Leírás |
|---------|--------|
| `verify` | FRAM tartalom összehasonlítása az `image.bin`-nel |
| `write` | `image.bin` felírása a FRAM-ba, majd automatikus verify |
| `dump` | FRAM tartalom mentése `fram_dump.bin`-be a Pico fájlrendszerére |
| `read [start] [end]` | Hex dump a soros portra (teljes vagy részleges) |
| `peek <cím>` | Egy bájt olvasása |
| `poke <cím> <érték>` | Egy bájt írása |
| `test yes` | ⚠ DESTRUKTÍV — 6 mintával teszteli a FRAM-ot |
| `blank yes` | ⚠ DESTRUKTÍV — 0xFF-fel tölti ki a teljes tartományt |
| `check2` | XGecu-kompatibilitási ellenőrzés (0x0000 és 0x00AA) |

## Tipikus munkafolyamat

```
1. image.bin feltöltése Pico-ra (Thonny vagy mpremote)
2. > verify          – tartalom ellenőrzése
3. > write           – felírás, ha eltérés van
4. > verify          – megerősítés
5. > dump            – biztonsági másolat
```

## Telepítés a Pico-ra

```bash
# mpremote-tal:
mpremote connect auto cp <cal_ram_fájl>.bin :image.bin
mpremote connect auto cp main_pi_pico.py :main.py
mpremote connect auto reset
```

Thonny-val: Fájl → Save as → Raspberry Pi Pico → `main.py`

## Követelmények

- Raspberry Pi Pico (MicroPython firmware)
- MicroPython 1.20+
- Thonny IDE vagy `mpremote` a fájlok feltöltéséhez
