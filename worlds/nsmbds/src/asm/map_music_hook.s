@ Overlay 8, 0x020EDD00. The world map keeps its sound effects and Toad
@ House music resident, then loads one randomized world theme at a time.
.arm

load_map_audio:
    push {r4, lr}
    mov r0, #29
    bl 0x02011C34                     @ SND::loadMenuSounds
    ldr r4, sound_heap
    ldr r0, [r4]
    bl 0x0205F2D4                     @ NNS_SndHeapSaveState
    adr r1, map_audio_state
    str r0, [r1]
    mvn r0, #0
    str r0, [r1, #4]
    pop {r4, pc}

play_map_theme:
    push {r4-r6, lr}
    mov r4, r0
    mov r5, r1
    adr r6, map_audio_state
    ldr r2, [r6, #4]
    cmp r4, r2
    beq play_theme
    ldr r1, [r6]
    cmp r1, #0
    ble load_theme
    ldr r0, sound_heap
    ldr r0, [r0]
    bl 0x0205F1F0                     @ NNS_SndHeapLoadState
load_theme:
    mvn r0, #0
    str r0, [r6, #4]
    mov r0, r4
    bl 0x0204F194                     @ SND::Internal::loadSeq
    cmp r0, #0
    popeq {r4-r6, pc}
    str r4, [r6, #4]
play_theme:
    mov r0, r4
    mov r1, r5
    pop {r4-r6, lr}
    b 0x02011E7C                      @ SND::playBGM

sound_heap:
    .word 0x0208FBB8
map_audio_state:
    .word 0, -1
