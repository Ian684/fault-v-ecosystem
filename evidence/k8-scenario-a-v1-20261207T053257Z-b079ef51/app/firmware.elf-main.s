	.file	"main.c"
	.option nopic
	.option norelax
	.attribute arch, "rv32i2p1"
	.attribute unaligned_access, 0
	.attribute stack_align, 16
	.text
	.globl	__divsi3
	.globl	__modsi3
	.globl	__udivsi3
	.globl	__umodsi3
	.globl	__mulsi3
	.section	.text.startup.main,"ax",@progbits
	.align	2
	.globl	main
	.type	main, @function
main:
	addi	sp,sp,-32
	sw	s2,16(sp)
	lui	s2,%hi(completed)
	lw	a4,%lo(completed)(s2)
	sw	ra,28(sp)
	sw	s0,24(sp)
	sw	s1,20(sp)
	li	a5,2
	bne	a4,zero,.L1
	lui	s1,%hi(capture)
	addi	a5,s1,%lo(capture)
	lw	a3,0(a5)
	li	a4,67305472
	addi	a4,a4,513
	addi	s1,s1,%lo(capture)
	li	a5,2
	bne	a3,a4,.L1
	lw	a3,4(s1)
	li	a4,67371008
	addi	a4,a4,-257
	bne	a3,a4,.L1
	li	a4,536870912
	lw	a3,772(a4)
	addi	a4,a4,772
	andi	a3,a3,1
	beq	a3,zero,.L3
.L5:
	li	a5,3
.L1:
	lw	ra,28(sp)
	lw	s0,24(sp)
	lw	s1,20(sp)
	lw	s2,16(sp)
	mv	a0,a5
	addi	sp,sp,32
	jr	ra
.L3:
	li	a3,536870912
	sw	s1,776(a3)
	li	a2,268500992
	li	a3,536870912
	sw	a2,784(a3)
	li	a3,536870912
	sw	a5,788(a3)
	li	a3,1
	li	a5,536870912
	sw	a3,768(a5)
	li	a3,256
.L7:
	lw	a5,0(a4)
	andi	a2,a5,2
	beq	a2,zero,.L4
	li	a4,536870912
	lw	a3,792(a4)
	li	a4,536870912
	addi	a4,a4,796
	lw	a4,0(a4)
	andi	a5,a5,4
	bne	a5,zero,.L5
	li	a5,2
	bne	a3,a5,.L5
	li	a4,268500992
	li	a5,268500992
	addi	a4,a4,4
	lw	s0,0(a5)
	lw	a4,0(a4)
	li	a5,16842752
	addi	a5,a5,257
 #APP
# 28 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 0, s0, s0, a5
# 0 "" 2
# 28 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 0, a5, a4, a5
# 0 "" 2
 #NO_APP
	li	a4,14
	add	s0,s0,a5
	li	a5,4
	bne	s0,a4,.L1
	li	a5,-12288
	addi	a5,a5,-57
	sw	a5,0(sp)
	li	a4,37
	li	a5,12288
	sw	a4,4(sp)
	addi	a5,a5,57
	sw	a5,8(sp)
	sw	a4,12(sp)
	lw	a0,0(sp)
	lw	a1,4(sp)
	call	__divsi3
	li	a4,-333
	li	a5,9
	bne	a0,a4,.L1
	lw	a0,0(sp)
	lw	a1,4(sp)
	call	__modsi3
	li	a4,-24
	li	a5,9
	bne	a0,a4,.L1
	lw	a0,8(sp)
	lw	a1,12(sp)
	call	__udivsi3
	li	a4,333
	li	a5,9
	bne	a0,a4,.L1
	lw	a0,8(sp)
	lw	a1,12(sp)
	call	__umodsi3
	li	a4,24
	li	a5,9
	bne	a0,a4,.L1
	lw	a0,8(sp)
	lw	a1,12(sp)
	call	__mulsi3
	li	a4,458752
	addi	a4,a4,-1987
	li	a5,9
	bne	a0,a4,.L1
	li	a5,1
	sw	a5,%lo(completed)(s2)
	sw	zero,0(s1)
	li	a5,536870912
	sw	s0,512(a5)
	li	a4,65
	li	a5,536870912
	sw	a4,256(a5)
	li	a5,1
	j	.L1
.L4:
	andi	a5,a5,1
	beq	a5,zero,.L5
	addi	a3,a3,-1
	bne	a3,zero,.L7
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
