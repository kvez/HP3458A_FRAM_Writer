# main.py — FM18W08 párhuzamos F-RAM vezérlő, Raspberry Pi Pico + MicroPython
#
# Hardver:
#   FM18W08 (256 Kbit = 32K×8 F-RAM)
#   Csak az alsó 2K×8 tartomány (0x0000–0x07FF) érhető el, mert
#   A11–A14 vonalak fizikailag GND-re vannak kötve!
#   Táp: 3.3 V a Pico 3V3 kimenetéről.
#
# FIGYELEM:
#   'test yes' és 'blank yes' parancsok DESTRUKTÍVAK – felülírják a tartalmat!
#   Kalibrációs adattartalom esetén először dumpolj ('dump'), csak utána tesztelj!
#
# USB soros konzolon (pl. Thonny Shell, mpremote) keresztül használható.

from machine import Pin
import time
import sys
import os

# ============================================================
# Konfiguráció
# ============================================================

FRAM_SIZE  = 2048       # Használt tartomány: 2K × 8 bájt
FRAM_START = 0x0000     # Kezdőcím
FRAM_END   = 0x07FF     # Végcím (inclusive)
IMAGE_FILE   = "image.bin"      # Forrás fájl a Pico fájlrendszerén
DUMP_FILE    = "fram_dump.bin"  # Dump kimenet a Pico fájlrendszerén
BUS_DELAY_US = 10               # Buszvezeték késleltetés µs-ban – MicroPython alatt a 10 µs biztonságos

# ============================================================
# Pin kiosztás (lásd bekötési táblázat a howto.txt-ben)
# ============================================================

# Cím vonalak A0–A10 → Pico GP0–GP10
_ADDR_NUMS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

# Adat vonalak DQ0–DQ7 → Pico GP11–GP18
_DATA_NUMS = [11, 12, 13, 14, 15, 16, 17, 18]

_CE_NUM = 19  # /CE → GP19, aktív LOW (chip enable, latch-eli a címet lefutó élre)
_OE_NUM = 20  # /OE → GP20, aktív LOW (output enable, FRAM hajtja az adatbuszt)
_WE_NUM = 21  # /WE → GP21, aktív LOW (write enable)

# ============================================================
# Pin objektumok inicializálása
# ============================================================

# Cím vonalak: output, kezdeti érték 0
_addr = [Pin(n, Pin.OUT, value=0) for n in _ADDR_NUMS]

# Adat vonalak: kezdetben input (buszütközés elkerülése induláskor)
_data = [Pin(n, Pin.IN) for n in _DATA_NUMS]

# Vezérlő jelek: output, HIGH = inaktív állapotból indulunk
_ce = Pin(_CE_NUM, Pin.OUT, value=1)
_oe = Pin(_OE_NUM, Pin.OUT, value=1)
_we = Pin(_WE_NUM, Pin.OUT, value=1)

# ============================================================
# Alacsony szintű busz függvények
# ============================================================

def safe_state():
    """Biztonságos állapotba helyezés: /CE, /OE, /WE = HIGH, adatbusz = input."""
    _ce.value(1)
    _oe.value(1)
    _we.value(1)
    data_bus_input()


def set_address(addr):
    """11-bites cím beállítása az A0–A10 vonalakon."""
    for i in range(11):
        _addr[i].value((addr >> i) & 1)


def data_bus_input():
    """Adatbusz (GP11–GP18) átállítása input módba. Hívni kell olvasás előtt."""
    for pin in _data:
        pin.init(Pin.IN)


def data_bus_output():
    """Adatbusz (GP11–GP18) átállítása output módba. Hívni kell írás előtt."""
    for pin in _data:
        pin.init(Pin.OUT, value=0)


def write_data_bus(value):
    """Egy bájt kiírása az adatbuszra. Előtte data_bus_output() szükséges!"""
    for i in range(8):
        _data[i].value((value >> i) & 1)


def read_data_bus():
    """Egy bájt beolvasása az adatbuszról. Előtte data_bus_input() szükséges!"""
    v = 0
    for i in range(8):
        v |= (_data[i].value() << i)
    return v


def fram_read_byte(addr):
    """
    Egy bájt olvasása az FM18W08-ból.
    Sorrend az adatlap alapján:
      /CE, /OE, /WE = HIGH → adatbusz input → cím beállítása →
      /CE LOW (cím latch) → /OE LOW (FRAM hajtja buszt) → adat olvasás →
      /OE HIGH → /CE HIGH (precharge)
    """
    _ce.value(1)
    _oe.value(1)
    _we.value(1)
    data_bus_input()        # FRAM fog hajtani, Pico input legyen
    set_address(addr)
    time.sleep_us(BUS_DELAY_US)  # cím stabilizálódik
    _ce.value(0)                 # /CE LOW → lefutó él latch-eli a címet
    time.sleep_us(BUS_DELAY_US)
    _oe.value(0)                 # /OE LOW → FRAM hajtja az adatbuszt
    time.sleep_us(BUS_DELAY_US)
    data = read_data_bus()       # adat beolvasása
    _oe.value(1)                 # /OE HIGH → FRAM leválaszt
    _ce.value(1)                 # /CE HIGH → precharge
    time.sleep_us(BUS_DELAY_US)
    return data


def fram_write_byte(addr, value):
    """
    Egy bájt írása az FM18W08-ba.
    Sorrend az adatlap alapján:
      /CE, /OE, /WE = HIGH → cím és adat beállítása → adatbusz output →
      /CE LOW (cím latch) → /WE LOW (írás) → /WE HIGH (írás vége, FRAM tárolja) →
      /CE HIGH (precharge) → adatbusz visszakapcsolva inputra
    Fontos: /OE végig HIGH marad → a FRAM NEM hajtja az adatbuszt!
    """
    _ce.value(1)
    _oe.value(1)            # /OE HIGH marad egész írás alatt!
    _we.value(1)
    set_address(addr)
    data_bus_output()             # Pico hajtja az adatbuszt
    write_data_bus(value)
    time.sleep_us(BUS_DELAY_US)  # cím + adat stabilizálódik
    _ce.value(0)                  # /CE LOW → lefutó él latch-eli a címet
    time.sleep_us(BUS_DELAY_US)
    _we.value(0)                  # /WE LOW → írás kezdete
    time.sleep_us(BUS_DELAY_US)
    _we.value(1)                  # /WE HIGH → írás vége (F-RAM tárolja az adatot)
    time.sleep_us(BUS_DELAY_US)
    _ce.value(1)                  # /CE HIGH → precharge
    time.sleep_us(BUS_DELAY_US)
    data_bus_input()              # adatbusz visszakapcsolva inputra (biztonság)


def fram_read_block(start, length):
    """Blokk olvasása a FRAM-ból. Visszatér: bytearray."""
    buf = bytearray(length)
    for i in range(length):
        buf[i] = fram_read_byte(start + i)
    return buf


def fram_write_block(start, data):
    """Blokk írása a FRAM-ba. 'data': bytes vagy bytearray."""
    for i in range(len(data)):
        fram_write_byte(start + i, data[i])


def verify_against_file(filename):
    """
    Összehasonlítja a FRAM 0x0000–0x07FF tartalmát a megadott fájl tartalmával.
    Visszatér: (ok: bool, mismatch_count: int, mismatches: list[(addr, exp, act)])
    Ha fájlhiba: ok=False, count=-1, mismatches=[].
    """
    try:
        size = os.stat(filename)[6]
    except OSError:
        print("HIBA: '%s' nem található a Pico fájlrendszerén!" % filename)
        return False, -1, []

    if size != FRAM_SIZE:
        print("HIBA: '%s' mérete %d bájt, elvárt: %d" % (filename, size, FRAM_SIZE))
        return False, -1, []

    mismatches = []
    count = 0

    with open(filename, "rb") as f:
        for addr in range(FRAM_SIZE):
            exp = f.read(1)[0]
            act = fram_read_byte(addr)
            if exp != act:
                count += 1
                if len(mismatches) < 20:
                    mismatches.append((addr, exp, act))

    return (count == 0), count, mismatches


# ============================================================
# Parancs kezelők
# ============================================================

def cmd_help():
    print(
        "\n"
        "Elérhető parancsok:\n"
        "  help                  – Parancs lista\n"
        "  info                  – Konfiguráció megjelenítése\n"
        "  read                  – 2048 bájt hex dump (teljes tartomány)\n"
        "  read START END        – Részleges olvasás (pl. read 0x0000 0x00FF)\n"
        "  dump                  – 2048 bájt mentése fram_dump.bin-be\n"
        "  verify                – image.bin és FRAM tartalom összehasonlítása\n"
        "  write                 – image.bin felírása FRAM-ba (auto-verify)\n"
        "  test yes              – DESTRUKTÍV teszt! Felülírja a tartalmat!\n"
        "  blank yes             – DESTRUKTÍV! Kitölti 0xFF-fel\n"
        "  check2                – 0x0000 és 0x00AA ellenőrzése (XGecu gyanús címek)\n"
        "  peek ADDR             – Egy bájt olvasása  (pl. peek 0x0010)\n"
        "  poke ADDR ERTEK       – Egy bájt írása     (pl. poke 0x0010 0x5A)\n"
    )


def cmd_info():
    print(
        "\n"
        "FM18W08 F-RAM konfiguráció:\n"
        "  IC:             Infineon/Cypress/Ramtron FM18W08\n"
        "  Teljes méret:   256 Kbit (32K x 8)\n"
        "  Használt méret: 2048 bájt (2K x 8)\n"
        "  Cím tartomány:  0x0000 – 0x07FF\n"
        "  A11–A14 pin:    FIZIKAILAG GND-RE KÖTVE → csak az alsó 2KB bank!\n"
        "  Tápfeszültség:  3.3 V (Pico 3V3 kimenet)\n"
        "  Interface:      Párhuzamos 8-bit, /CE latch-cím, /OE read, /WE write\n"
    )


def cmd_read(args):
    """Hex dump olvasás. Opcionálisan: read START END (mindkettő inclusive)."""
    if len(args) == 2:
        try:
            start = int(args[0], 0)
            end   = int(args[1], 0)
        except ValueError:
            print("HIBA: Érvénytelen cím formátum. Pl.: read 0x0000 0x00FF")
            return
        if start < FRAM_START or end > FRAM_END or start > end:
            print("HIBA: Tartomány 0x%04X–0x%04X, start <= end" % (FRAM_START, FRAM_END))
            return
        length = end - start + 1
    else:
        start  = FRAM_START
        length = FRAM_SIZE

    print("Olvasás: 0x%04X – 0x%04X (%d bájt)" % (start, start + length - 1, length))
    data = fram_read_block(start, length)

    # 16 bájtos sorok, cím | hex | ASCII
    for off in range(0, length, 16):
        addr = start + off
        row  = data[off:off + 16]
        hex_s = " ".join("%02X" % b for b in row)
        asc_s = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        print("  %04X: %-48s  %s" % (addr, hex_s, asc_s))


def cmd_dump():
    """Teljes FRAM tartalom mentése fram_dump.bin-be."""
    print("Dump: FRAM → %s  (%d bájt)..." % (DUMP_FILE, FRAM_SIZE))
    data = fram_read_block(FRAM_START, FRAM_SIZE)
    with open(DUMP_FILE, "wb") as f:
        f.write(data)
    print("DUMP OK: %d bájt elmentve → %s" % (FRAM_SIZE, DUMP_FILE))
    safe_state()


def cmd_verify():
    """image.bin vs FRAM összehasonlítás."""
    print("Verifikáció: %s vs FRAM 0x%04X–0x%04X..." % (IMAGE_FILE, FRAM_START, FRAM_END))
    ok, count, mismatches = verify_against_file(IMAGE_FILE)

    if count == -1:
        return  # Hibaüzenet már kiírva

    if mismatches:
        print("Első %d eltérés (összes: %d):" % (len(mismatches), count))
        print("  %-6s  %-8s  %-8s" % ("Cím", "Elvárt", "Olvasott"))
        for addr, exp, act in mismatches:
            print("  0x%04X   0x%02X      0x%02X" % (addr, exp, act))

    print("VERIFY OK" if ok else "VERIFY FAILED: %d eltérés" % count)
    safe_state()


def cmd_write():
    """image.bin felírása a FRAM-ba, majd automatikus verify."""
    try:
        size = os.stat(IMAGE_FILE)[6]
    except OSError:
        print("HIBA: '%s' nem található a Pico fájlrendszerén!" % IMAGE_FILE)
        return
    if size != FRAM_SIZE:
        print("HIBA: '%s' mérete %d bájt, elvárt: %d" % (IMAGE_FILE, size, FRAM_SIZE))
        return

    print("Írás: %s → FRAM 0x%04X–0x%04X (%d bájt)..." % (
        IMAGE_FILE, FRAM_START, FRAM_END, FRAM_SIZE))

    with open(IMAGE_FILE, "rb") as f:
        image = f.read()

    for i in range(FRAM_SIZE):
        fram_write_byte(FRAM_START + i, image[i])
        if (i + 1) % 256 == 0:
            print("  Írva: %d / %d bájt..." % (i + 1, FRAM_SIZE))

    print("Írás kész. Verifikáció...")
    ok, count, mismatches = verify_against_file(IMAGE_FILE)

    if count == -1:
        return

    if mismatches:
        print("Eltérések (%d db):" % count)
        for addr, exp, act in mismatches:
            print("  0x%04X: elvárt 0x%02X, olvasott 0x%02X" % (addr, exp, act))

    print("WRITE OK" if ok else "WRITE FAILED: %d eltérés!" % count)
    safe_state()


def cmd_test():
    """
    DESTRUKTÍV teszt: 6 mintával írja/olvassa a 0x0000–0x07FF tartományt.
    Figyelmeztetés: a kalibrációs tartalom felül lesz írva!
    """
    print("=" * 54)
    print("!! DESTRUKTÍV TESZT – FRAM tartalom FELÜL LESZ ÍRVA !!")
    print("!! Kalibrációs adat esetén ELŐBB futtasd: dump       !!")
    print("!! A teszt után kötelező: write + verify              !!")
    print("!! Műszerbe csak write + VERIFY OK után kerüljön!     !!")
    print("=" * 54)

    # (minta_érték vagy kulcs, leíró szöveg)
    patterns = [
        (0x00,      "0x00 – csupa nulla"),
        (0xFF,      "0xFF – csupa egy"),
        (0x55,      "0x55 – 01010101"),
        (0xAA,      "0xAA – 10101010"),
        ("addr_lo", "addr & 0xFF  – cím alacsony bájtja"),
        ("addr_hi", "addr >> 8    – cím magas bájtja"),
    ]

    overall_pass = True

    for pat, name in patterns:
        print("\nMinta: %s" % name)

        # Írás
        for i in range(FRAM_SIZE):
            addr = FRAM_START + i
            if   pat == "addr_lo": val = i & 0xFF
            elif pat == "addr_hi": val = i >> 8
            else:                  val = pat
            fram_write_byte(addr, val)

        # Visszaolvasás és ellenőrzés
        fails = 0
        for i in range(FRAM_SIZE):
            addr = FRAM_START + i
            if   pat == "addr_lo": exp = i & 0xFF
            elif pat == "addr_hi": exp = i >> 8
            else:                  exp = pat
            got = fram_read_byte(addr)
            if got != exp:
                if fails < 5:
                    print("  FAIL 0x%04X: elvárt 0x%02X, kapott 0x%02X" % (addr, exp, got))
                fails += 1

        if fails == 0:
            print("  PASS")
        else:
            print("  FAIL (%d hiba)" % fails)
            overall_pass = False

    print("\n" + "=" * 54)
    print("TEST PASS" if overall_pass else "TEST FAIL")
    print("=" * 54)
    print("FIGYELEM: FRAM tartalom felül lett írva!")
    print("Ha szükséges, futtasd: write  (image.bin visszaállításához)")
    safe_state()


def cmd_blank():
    """DESTRUKTÍV: 0xFF-el tölti ki a teljes 2048 bájtos tartományt."""
    print("=" * 54)
    print("!! DESTRUKTÍV BLANK – FRAM 0x0000–0x07FF = 0xFF       !!")
    print("!! Kalibrációs adat esetén ELŐBB futtasd: dump        !!")
    print("!! A blank után kötelező: write + verify              !!")
    print("!! Műszerbe csak write + VERIFY OK után kerüljön!     !!")
    print("=" * 54)
    for i in range(FRAM_SIZE):
        fram_write_byte(FRAM_START + i, 0xFF)
        if (i + 1) % 256 == 0:
            print("  Törölve: %d / %d bájt..." % (i + 1, FRAM_SIZE))
    print("BLANK OK: 2048 bájt = 0xFF")
    safe_state()


def cmd_check2():
    """
    Az XGecu-nál hibásnak látszott két cím gyors ellenőrzése image.bin elvárt értékei alapján.
    0x0000 és 0x00AA olvasása FRAM-ból, összehasonlítás image.bin-nel.
    """
    CHECK_ADDRS = [0x0000, 0x00AA]
    try:
        with open(IMAGE_FILE, "rb") as f:
            image = f.read()
        has_image = True
    except OSError:
        print("FIGYELEM: '%s' nem elérhető – csak FRAM értékek lesznek kiírva." % IMAGE_FILE)
        image = None
        has_image = False

    print("check2 – gyanús címek (XGecu eltérést mutatott itt):")
    print("  %-6s  %-8s  %-8s  %s" % ("Cím", "Elvárt", "FRAM", "Eredm."))
    all_ok = True
    for addr in CHECK_ADDRS:
        fram_val = fram_read_byte(addr)
        if has_image and addr < len(image):
            exp = image[addr]
            match = fram_val == exp
            if not match:
                all_ok = False
            print("  0x%04X   0x%02X      0x%02X      %s" % (addr, exp, fram_val, "OK" if match else "ELTERES"))
        else:
            print("  0x%04X   --        0x%02X" % (addr, fram_val))
    if has_image:
        print("check2 " + ("OK" if all_ok else "FAILED"))
    safe_state()


def cmd_peek(args):
    """Egy bájt olvasása adott FRAM-címről."""
    if not args:
        print("Használat: peek ADDR  (pl. peek 0x0010)")
        return
    try:
        addr = int(args[0], 0)
    except ValueError:
        print("HIBA: Érvénytelen cím. Pl.: peek 0x0010")
        return
    if not (FRAM_START <= addr <= FRAM_END):
        print("HIBA: Cím 0x%04X–0x%04X tartományon kívül" % (FRAM_START, FRAM_END))
        return
    val = fram_read_byte(addr)
    print("0x%04X = 0x%02X  (%3d dec, 0b%s bin)" % (addr, val, val, bin(val)[2:].zfill(8)))


def cmd_poke(args):
    """Egy bájt írása adott FRAM-címre, majd azonnali visszaolvasás."""
    if len(args) < 2:
        print("Használat: poke ADDR ERTEK  (pl. poke 0x0010 0x5A)")
        return
    try:
        addr  = int(args[0], 0)
        value = int(args[1], 0)
    except ValueError:
        print("HIBA: Érvénytelen cím vagy érték. Pl.: poke 0x0010 0x5A")
        return
    if not (FRAM_START <= addr <= FRAM_END):
        print("HIBA: Cím 0x%04X–0x%04X tartományon kívül" % (FRAM_START, FRAM_END))
        return
    if not (0 <= value <= 255):
        print("HIBA: Érték 0–255 (0x00–0xFF) között kell legyen")
        return

    fram_write_byte(addr, value)
    rb = fram_read_byte(addr)
    ok = "OK" if rb == value else ("ELTERES! Elvárt: 0x%02X" % value)
    print("Írva:          0x%04X <- 0x%02X" % (addr, value))
    print("Visszaolvasás: 0x%04X =  0x%02X  [%s]" % (addr, rb, ok))


# ============================================================
# Fő parancssori ciklus
# ============================================================

def main():
    safe_state()
    print("\n" + "=" * 54)
    print("  FM18W08 F-RAM vezérlő — Raspberry Pi Pico")
    print("  Tartomány: 2048 bájt (0x0000–0x07FF)")
    print("  A11–A14 = GND (alsó 2KB bank rögzítve)")
    print("  Gépeld: help")
    print("=" * 54 + "\n")

    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nKilépés. Biztonságos állapotba helyezés...")
            safe_state()
            break

        if not line:
            continue

        parts = line.split()
        cmd   = parts[0].lower()
        args  = parts[1:]

        try:
            if   cmd == "help":   cmd_help()
            elif cmd == "info":   cmd_info()
            elif cmd == "read":   cmd_read(args)
            elif cmd == "dump":   cmd_dump()
            elif cmd == "verify": cmd_verify()
            elif cmd == "write":  cmd_write()
            elif cmd == "test":
                if args and args[0].lower() == "yes":
                    cmd_test()
                else:
                    print("FIGYELEM: 'test' DESTRUKTIV! Megerősítés szükséges: test yes")
            elif cmd == "blank":
                if args and args[0].lower() == "yes":
                    cmd_blank()
                else:
                    print("FIGYELEM: 'blank' DESTRUKTIV! Megerősítés szükséges: blank yes")
            elif cmd == "check2": cmd_check2()
            elif cmd == "peek":   cmd_peek(args)
            elif cmd == "poke":   cmd_poke(args)
            else:
                print("Ismeretlen parancs: '%s'  (gépeld: help)" % cmd)
        except Exception as e:
            # Hiba esetén mindig biztonságos állapotba visszatérés
            safe_state()
            print("HIBA: %s" % str(e))


# Program belépési pont
main()
