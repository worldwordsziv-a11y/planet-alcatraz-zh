    .section .rdata,"dr"
    .balign 16
    .globl _payload_d3d9_start
    .globl _payload_d3d9_end
_payload_d3d9_start:
    .incbin "dist/d3d9.dll"
_payload_d3d9_end:

    .balign 16
    .globl _payload_media_start
    .globl _payload_media_end
_payload_media_start:
    .incbin "dist/media99.bm"
_payload_media_end:
/* rebuild 20261227-210111 */
/* refresh video subtitles v1.1.2 */
/* v1.1.2 glossary sync */
/* v1.1.2 1C and intro1 */
/* v1.1.3 full idiomatic German loanwords */
/* v1.1.4 strict CJK wrap & baseline fix */
/* v1.1.4b idempotent wrap fix */
