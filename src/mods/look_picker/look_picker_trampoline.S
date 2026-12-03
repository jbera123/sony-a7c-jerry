.syntax unified
.thumb

.global lp_event_push_trampoline
.global lp_orig_event_push
.hidden lp_event_push_trampoline
.hidden lp_orig_event_push

@ Hook at libObj.so + 0x0089a0bc (_ZN12EventManager4pushEP5Eventb).
@ Reference libObj.so base = 0x05d00000; relocatable via SMOD v2 RLC1.
.thumb_func
lp_event_push_trampoline:
    b.w lp_event_push_hook

.thumb_func
lp_orig_event_push:
    push.w {r4, r5, r6, r7, r8, lr}
    sub sp, #0x10
    mov r4, r0
    add r7, sp, #8
    mov r0, r1
    ldr pc, .L_ret_event_push

.align 2
.L_ret_event_push:
    .word 0x05d00000 + 0x0089a0c9

.section .note.GNU-stack,"",%progbits
