"""Rebuild the checked-in A2DE Minigame hooks (development: keystone-engine)."""

import struct
from pathlib import Path

from keystone import KS_ARCH_ARM, KS_MODE_ARM, Ks

BASE = 0x02106620  # after overlay 128's original BSS; BSS addresses stay fixed
MENU_BASE = 0x0213B360  # after overlay 130's original BSS
CONTROL = 0x02000EC0
SAVE_ORDER = (4, 0, 5, 6, 7, 1, 8, 9, 10, 11, 2, 12, 13, 14, 15, 16, 17, 3)
SCENES = (
    0x157,
    0x155,
    0x154,
    0x160,
    0x15B,
    0x165,
    0x164,
    0x163,
    0x161,
    0x162,
    0x15E,
    0x15C,
    0x15D,
    0x15F,
    0x159,
    0x158,
    0x15A,
    0x156,
)
SAVE = "push {r0-r12, lr}; mrs r12, cpsr; push {r11, r12};"
RESTORE = "pop {r11, r12}; msr cpsr_f, r12; pop {r0-r12, lr};"
ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)


def native_text(text):
    """A2DE's minigame BMG font uses glyph indices, not Unicode."""
    punctuation = {" ": 0xE3, "\n": 0xFD, "!": 0xE1, "?": 0xE0, "'": 0xE5, ",": 0xE9, "-": 0xF2, ".": 0xE2}
    values = []
    for char in text:
        if "A" <= char <= "Z":
            values.append(0xA0 + ord(char) - ord("A"))
        elif "a" <= char <= "z":
            values.append(0xBA + ord(char) - ord("a"))
        elif char in punctuation:
            values.append(punctuation[char])
        else:
            raise ValueError(f"Unsupported native Minigame character {char!r}; use the A2DE font alphabet.")
    return struct.pack("<" + "H" * (len(values) + 1), *values, 0xFF)


def assemble(source, address):
    return bytes(ks.asm(source, address)[0])


def build(protocol=2):
    if protocol not in (1, 2):
        raise ValueError("Unsupported minigame hook protocol")
    code = bytearray(0xD00 if protocol == 2 else 0x780)

    def put(offset, source, limit=0x100):
        raw = assemble(source, BASE + offset)
        if len(raw) > limit:
            raise ValueError((hex(offset), len(raw), limit))
        code[offset : offset + len(raw)] = raw

    lookup, best = BASE + 0x500, BASE + 0x600
    put(
        0,
        SAVE
        + f"""
        bl {lookup}; cmp r0, #0; blt done
        cmp r0, #2; beq done; cmp r0, #12; beq done; cmp r0, #13; beq done
        cmp r0, #4; beq done; cmp r0, #7; beq done
        ldr r1, [sp, #8]; mov r2, #0; bl {best}
      done: {RESTORE}
        push {{r4, lr}}; b 0x020b94a0
    """,
    )
    put(
        0x100,
        SAVE
        + f"""
        bl {lookup}; cmp r0, #4; beq race; cmp r0, #7; bne done
      race: ldr r1, =0x02104384; ldr r1, [r1]; add r1, r1, #0x2500
        ldr r1, [r1, #12]; mov r2, #1; bl {best}
      done: {RESTORE}
        push {{r4, r5, r6, lr}}; b 0x020b92d0
    """,
    )
    put(
        0x200,
        SAVE
        + f"""
        bl {lookup}; cmp r0, #2; beq card; cmp r0, #12; bne other_card
        /* Poker's draw/refund path also increments its vanilla star field.
           Only the actual winning-hand caller may increment our win count. */
        ldr r1, [sp, #60]; ldr r2, =0x020cd93c
        cmp r1, r2; bne done; b card
      other_card:
        cmp r0, #13; bne done
      card: mov r4, r0; bl 0x020b921c
        add r0, r0, #1; ldr r1, [sp, #12]; cmp r0, r1; bne done
        ldr r3, ={CONTROL}; ldr r1, [r3, #88]; add r1, r1, #1
        str r1, [r3, #88]; mov r0, r4; mov r2, #0; bl {best}
      done: {RESTORE}
        push {{r4, r5, lr}}; b 0x020b9150
    """,
    )
    put(
        0x300,
        "str r4, [r0];"
        + SAVE
        + f"""
        ldr r0, ={CONTROL}; ldr r1, [r0]; ldr r2, =0x474d5041
        cmp r1, r2; moveq r1, #0; streq r1, [r0, #88]
        {RESTORE} b 0x020bb3f8
    """,
    )
    put(
        0x500,
        f"""
        ldr r2, =0x02085990; ldr r2, [r2]; cmp r2, #1; bne invalid
        ldr r3, ={CONTROL}; ldr r2, [r3]; ldr r12, =0x474d5041
        cmp r2, r12; bne invalid; ldr r2, [r3, #4]; cmp r2, #{protocol}; bne invalid
        ldr r1, =0x02104384; ldr r1, [r1]
        ldr r2, =0x02000000; cmp r1, r2; blo invalid
        ldr r2, =0x023fd000; cmp r1, r2; bhs invalid
        ldrb r2, [r1, #9]; cmp r2, #18; bhs invalid
        ldr r12, ={BASE + 0x700}; ldrb r0, [r12, r2]
        add r12, r12, #20; add r12, r12, r0, lsl #1; ldrh r2, [r12]
        ldrh r1, [r1, #12]; cmp r1, r2; bne invalid
        mov r2, #1; mov r2, r2, lsl r0
        ldr r1, [r3, #8]; tst r1, r2; beq invalid
        ldr r1, [r3, #12]; tst r1, r2; beq invalid
        bx lr
      invalid: mvn r0, #0; bx lr
    """,
    )
    put(
        0x600,
        f"""
        cmp r1, #0; bxle lr; ldr r3, =1000000; cmp r1, r3; bxhi lr
        ldr r3, ={CONTROL + 16}; add r3, r3, r0, lsl #2; ldr r12, [r3]
        cmp r2, #0; bne timed
        cmp r1, r12; strhi r1, [r3]; bx lr
      timed: cmp r12, #0; streq r1, [r3]; bxeq lr
        cmp r1, r12; strlo r1, [r3]; bx lr
    """,
    )
    code[0x700:0x712] = bytes(SAVE_ORDER)
    struct.pack_into("<18H", code, 0x714, *SCENES)
    if protocol == 2:
        # Claim IDs and totals are restored together by the client. Active IDs
        # stay in the savestate: replaying a claimed attempt cannot add it twice.
        put(
            0x100,
            SAVE
            + f"""
            bl {lookup}; cmp r0, #0; blt done
            bl {BASE + 0x800}
          done: {RESTORE}
            push {{r4, r5, r6, lr}}; b 0x020b92d0
        """,
        )
        put(
            0x200,
            SAVE
            + f"""
            /* Count only the three actual win callers. Native stars can fall
               on losses, rise on Poker refunds, and stop rising at 9999. */
            bl {lookup}; cmp r0, #2; beq memory; cmp r0, #12; beq poker
            cmp r0, #13; bne done
            ldr r2, =0x020dc6c0; b caller
          memory: ldr r2, =0x020d980c; b caller
          poker: ldr r2, =0x020cd93c
          caller: ldr r1, [sp, #60]; cmp r1, r2; bne done
            mov r4, r0; bl {BASE + 0xA00}
          done: {RESTORE}
            push {{r4, r5, lr}}; b 0x020b9150
        """,
        )
        put(
            0x300,
            "str r4, [r0];"
            + SAVE
            + f"""
            ldr r3, ={CONTROL}; ldr r1, [r3]; ldr r2, =0x474d5041
            cmp r1, r2; bne done
            ldr r1, [r3, #4]; cmp r1, #2; bne done
            mov r1, #0; str r1, [r3, #88]
            bl {BASE + 0xB00}; str r0, [r3, #212]
          done: {RESTORE} b 0x020bb3f8
        """,
        )
        put(
            0x800,
            f"""
            cmp r0, #2; bxeq lr; cmp r0, #12; bxeq lr; cmp r0, #13; bxeq lr
            push {{r4, r5, r6, lr}}; mov r4, r0
            ldr r1, =0x02104384; ldr r1, [r1]; add r1, r1, #0x2500
            ldr r5, [r1, #20]; cmp r5, #0; ble done
            ldr r2, =1000000; cmp r5, r2; bhi done
            mov r6, r5
            cmp r4, #4; beq race; cmp r4, #7; bne claim
          race: ldr r1, [r1, #12]; cmp r1, #0; ble done
            cmp r1, r2; bhi done
            mov r2, #1; bl {best}; mov r6, #1
          claim: ldr r3, ={CONTROL}
            ldr r1, [r3, #204]; ldr r2, [r3, #208]
            cmp r1, r2; bls done
            str r1, [r3, #208]
            add r2, r3, #128; add r2, r2, r4, lsl #2
            ldr r1, [r2]; add r1, r1, r6
            ldr r0, =1000000000; cmp r1, r0; movhi r1, r0
            str r1, [r2]
          done: pop {{r4, r5, r6, pc}}
        """,
            0x200,
        )
        put(
            0xA00,
            f"""
            ldr r3, ={CONTROL}; ldr r0, [r3, #212]; cmp r0, #0; bxeq lr
            /* The live win ordinal rolls back with savestates. The claimed
               ordinal is restored by the client and suppresses replays. */
            ldr r1, [r3, #88]; ldr r2, =1000000; cmp r1, r2; bxhs lr
            add r1, r1, #1; str r1, [r3, #88]
            ldr r2, [r3, #216]; cmp r0, r2; bxlo lr; bhi accept
            ldr r2, [r3, #220]; cmp r1, r2; bxls lr
          accept: str r0, [r3, #216]; str r1, [r3, #220]
            str r1, [r3, #92]; mov r5, r1
            add r2, r3, #128; add r2, r2, r4, lsl #2
            ldr r1, [r2]; ldr r0, =1000000000; cmp r1, r0
            addlo r1, r1, #1; str r1, [r2]
            mov r1, r5; mov r0, r4; mov r2, #0; b {best}
        """,
        )
        put(
            0xB00,
            """
            ldr r0, [r3, #200]; mvn r1, #0; cmp r0, r1
            addlo r0, r0, #1; str r0, [r3, #200]; str r0, [r3, #204]; bx lr
        """,
        )
        put(
            0xC00,
            SAVE
            + f"""
            ldr r0, [sp, #8]; cmp r0, #0; bne done
            bl {lookup}; cmp r0, #0; blt done
            cmp r0, #2; beq done; cmp r0, #12; beq done; cmp r0, #13; beq done
            bl {BASE + 0xB00}
          done: {RESTORE}
            push {{r4, lr}}; b 0x020b93dc
        """,
        )
    # Tail-call the original ARM -> Thumb transition, preserving its link.
    menu = assemble(
        SAVE
        + f"""
        ldr r3, ={CONTROL}; ldr r2, [r3]; ldr r12, =0x474d5041
        cmp r2, r12; bne allow
        ldr r2, [r3, #4]; cmp r2, #{protocol}; bne deny
        mov r2, r1, lsr #8; and r2, r2, #255; cmp r2, #18; bhs allow
        ldr r12, =map; ldrb r2, [r12, r2]
        ldr r12, =scenes; add r12, r12, r2, lsl #1; ldrh r12, [r12]
        cmp r12, r0; bne allow
        mov r12, #1; mov r12, r12, lsl r2
        ldr r1, [r3, #8]; tst r1, r12; beq allow
        ldr r1, [r3, #12]; tst r1, r12; bne allow
      deny: ldr r1, [r3, #96]; add r1, r1, #1; str r1, [r3, #96]
        str r2, [r3, #100]
        mov r1, #0x150; add r1, r1, #3; str r1, [sp, #8]
        mov r1, #0; str r1, [sp, #12]
      allow: {RESTORE} ldr ip, =0x02024bed; bx ip
      .align 2
      map: .byte {",".join(map(str, SAVE_ORDER))}
      .align 2
      scenes: .hword {",".join(map(str, SCENES))}
    """,
        MENU_BASE,
    )
    # The instruction text is drawn with the game's BMG font into its own BG
    # buffers. Substitute a small private BMG while the synchronous native draw
    # runs; restore the shared message resource immediately afterwards.
    panel = bytearray(0x3000)
    panel[: len(menu)] = menu
    fake, state = MENU_BASE + 0x1000, MENU_BASE + 0x2FF0
    lock = MENU_BASE + 0x800

    def menu_put(offset, source, limit):
        raw = assemble(source, MENU_BASE + offset)
        if len(raw) > limit:
            raise ValueError(("menu", hex(offset), len(raw), limit))
        panel[offset : offset + len(raw)] = raw

    menu_put(
        0x200,
        SAVE
        + f"""
        ldr r4, ={state}; ldr r1, [sp, #12]; str r1, [r4, #4]
        bl {lock}; str r0, [r4]
        cmp r0, #0; blt original
        ldr r5, =0x0208ae48; ldr r6, [r5]; ldr r1, ={fake}; str r1, [r5]
        ldr r1, [sp, #12]; ldr r2, [sp, #16]; ldr r3, [sp, #20]
        sub sp, sp, #8; mov r7, #0; str r7, [sp]
        ldr ip, =0x0201846d; blx ip; add sp, sp, #8
        str r6, [r5]; b done
      original:
        ldr r0, [sp, #8]; ldr r1, [sp, #12]
        ldr r2, [sp, #16]; ldr r3, [sp, #20]
        sub sp, sp, #8; mov r7, #0; str r7, [sp]
        ldr ip, =0x0201846d; blx ip; add sp, sp, #8
      done: {RESTORE} bx lr
    """,
        0x200,
    )
    menu_put(
        0x400,
        SAVE
        + f"""
        bl {lock}; ldr r4, ={state}; ldr r1, [r4]; cmp r0, r1; beq unchanged
        /* Reconfigure exactly the native instruction BG/font, then clear its
           28 x 12 tile text rectangle so old lines cannot remain visible. */
        sub sp, sp, #16
        bl 0x02061fa4; mov r5, r0; bl 0x02062264; mov r6, r0; mov r3, r0
        mov r0, r5; mov r1, #0; mov r2, #15
        mov r7, #34; str r7, [sp]; mov r7, #28; str r7, [sp, #4]
        mov r7, #2; str r7, [sp, #8]; ldr ip, =0x02018a3d; blx ip
        mov r0, r6; mov r1, #0xc2; mov r2, #28; mov r3, #12
        ldr ip, =0x020189a9; blx ip
        add r0, r6, #0x184; mov r1, #28; mov r2, #12
        ldr ip, =0x02018979; blx ip
        ldr r0, =0x02137de0; ldrsh r0, [r0]
        ldr r1, [r4, #4]; mov r2, #0; mov r3, #0
        bl {MENU_BASE + 0x200}
        add sp, sp, #16
      unchanged: {RESTORE}
        push {{r4, r5, r6, r7, lr}}; b 0x021333e4
    """,
        0x300,
    )
    menu_put(
        0x800,
        f"""
        ldr r3, ={CONTROL}; ldr r1, [r3]; ldr r2, =0x474d5041
        cmp r1, r2; bne normal; ldr r1, [r3, #4]; cmp r1, #{protocol}; bne normal
        ldr r1, =0x0213b344; ldr r1, [r1]; cmp r1, #1; bne normal
        ldr r1, =0x02139604; ldrb r2, [r1, #3]; cmp r2, #18; bhs normal
        ldr r12, =map; ldrb r0, [r12, r2]
        ldr r12, =scenes; add r12, r12, r0, lsl #1; ldrh r2, [r12]
        ldrh r1, [r1]; cmp r1, r2; bne normal
        mov r2, #1; mov r2, r2, lsl r0
        ldr r1, [r3, #8]; tst r1, r2; beq normal
        ldr r1, [r3, #12]; tst r1, r2; bne normal
        bx lr
      normal: mvn r0, #0; bx lr
      .align 2
      map: .byte {",".join(map(str, SAVE_ORDER))}
      .align 2
      scenes: .hword {",".join(map(str, SCENES))}
    """,
        0x200,
    )
    # A minimal INF1 directory accepted by the native synchronous font routine.
    struct.pack_into("<I", panel, 0x1024, 0x100)
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
    from minigames import MINIGAMES, locked_message

    pos = 0x1128
    for index, game in enumerate(MINIGAMES):
        text = native_text(locked_message(game))
        struct.pack_into("<I", panel, 0x1030 + 8 * index, pos - 0x1128)
        panel[pos : pos + len(text)] = text
        pos += len(text)
    if pos >= 0x2FF0:
        raise ValueError("Native lock messages overlap state.")
    return bytes(code), bytes(panel)


if __name__ == "__main__":
    gameplay, menu = build()
    target = Path(__file__).resolve().parents[1] / "rom" / "minigame_hook.py"
    target.write_text(
        '''"""Generated by src/build_minigame_hook.py; USA/A2DE only."""\n'''
        f"GAMEPLAY_ADDRESS = {BASE:#x}\nMENU_ADDRESS = {MENU_BASE:#x}\n"
        f"SAVE_ORDER = {SAVE_ORDER!r}\nSCENES = {SCENES!r}\n"
        f"GAMEPLAY_CODE = bytes.fromhex({gameplay.hex()!r})\n"
        f"MENU_CODE = bytes.fromhex({menu.hex()!r})\n",
        encoding="utf-8",
    )
