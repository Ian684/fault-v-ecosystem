	.file	"main.c"
	.option nopic
	.option norelax
	.attribute arch, "rv32i2p1"
	.attribute unaligned_access, 0
	.attribute stack_align, 16
	.text
	.section	.text.startup.main,"ax",@progbits
	.align	2
	.globl	main
	.type	main, @function
main:
	lui	a1,%hi(completed)
	lw	a5,%lo(completed)(a1)
	li	a0,2
	bne	a5,zero,.L1
	lui	a4,%hi(capture)
	addi	a5,a4,%lo(capture)
	lw	a3,0(a5)
	li	a5,67305472
	addi	a5,a5,513
	addi	a4,a4,%lo(capture)
	bne	a3,a5,.L1
	lw	a3,4(a4)
	li	a5,67371008
	addi	a5,a5,-257
	bne	a3,a5,.L1
	li	a3,536870912
	lw	a5,772(a3)
	addi	a3,a3,772
	andi	a5,a5,1
	beq	a5,zero,.L3
.L5:
	li	a0,3
	ret
.L3:
	li	a5,536870912
	sw	a4,776(a5)
	li	a2,268500992
	li	a5,536870912
	sw	a2,784(a5)
	li	a5,536870912
	sw	a0,788(a5)
	li	a2,1
	li	a5,536870912
	sw	a2,768(a5)
	li	a2,256
.L7:
	lw	a5,0(a3)
	andi	a0,a5,2
	beq	a0,zero,.L4
	li	a3,536870912
	lw	a2,792(a3)
	li	a3,536870912
	addi	a3,a3,796
	lw	a3,0(a3)
	andi	a5,a5,4
	bne	a5,zero,.L5
	li	a5,2
	bne	a2,a5,.L5
	li	a2,268500992
	li	a5,268500992
	addi	a2,a2,4
	lw	a5,0(a5)
	li	a3,16842752
	lw	a2,0(a2)
	addi	a3,a3,257
 #APP
# 28 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 0, a5, a5, a3
# 0 "" 2
# 28 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 0, a3, a2, a3
# 0 "" 2
 #NO_APP
	add	a5,a5,a3
	li	a3,14
	li	a0,4
	bne	a5,a3,.L1
	li	a3,1
	sw	a3,%lo(completed)(a1)
	sw	zero,0(a4)
	li	a4,536870912
	sw	a5,512(a4)
	li	a5,536870912
	li	a4,65
	sw	a4,256(a5)
	li	a0,1
.L1:
	ret
.L4:
	andi	a5,a5,1
	beq	a5,zero,.L5
	addi	a2,a2,-1
	bne	a2,zero,.L7
	j	.L5
	.size	main, .-main
	.section	.bss.completed,"aw",@nobits
	.align	2
	.type	completed, @object
	.size	completed, 4
completed:
	.zero	4
	.globl	capture
	.section	.data.capture,"aw"
	.align	2
	.type	capture, @object
	.size	capture, 8
capture:
	.word	67305985
	.word	67370751
	.ident	"GCC: (13.2.0-11ubuntu1+12) 13.2.0"
