	.file	"fault_nn_v1.c"
	.option nopic
	.option norelax
	.attribute arch, "rv32i2p1"
	.attribute unaligned_access, 0
	.attribute stack_align, 16
	.text
	.section	.text.pack,"ax",@progbits
	.align	2
	.type	pack, @function
pack:
	mv	a4,a0
	add	a1,a0,a1
	li	a0,0
.L2:
	bne	a4,a1,.L3
	ret
.L3:
	lbu	a3,-1(a1)
	slli	a5,a0,8
	addi	a1,a1,-1
	or	a0,a3,a5
	j	.L2
	.size	pack, .-pack
	.section	.text.fv_nn_v1_products,"ax",@progbits
	.align	2
	.globl	fv_nn_v1_products
	.type	fv_nn_v1_products, @function
fv_nn_v1_products:
	addi	sp,sp,-48
	sw	s0,40(sp)
	neg	s0,a1
	sw	s1,36(sp)
	sw	s2,32(sp)
	sw	s4,24(sp)
	sw	ra,44(sp)
	sw	s3,28(sp)
	sw	s5,20(sp)
	sw	s6,16(sp)
	sw	s7,12(sp)
	andi	s0,s0,3
	mv	s2,a0
	mv	s4,a1
	mv	s1,a2
	bleu	s0,a2,.L5
	mv	s0,a2
.L5:
	beq	s0,zero,.L6
	mv	a1,s0
	mv	a0,s2
	call	pack
	mv	s3,a0
	mv	a1,s0
	mv	a0,s4
	add	s2,s2,s0
	add	s4,s4,s0
	sub	s1,s1,s0
	call	pack
 #APP
# 28 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 0, s3, s3, a0
# 0 "" 2
 #NO_APP
	mv	s0,s3
.L6:
	andi	s3,s2,3
	bne	s3,zero,.L7
	andi	a3,s1,-16
	add	a2,s2,a3
	mv	a5,s2
	mv	a4,s4
.L8:
	bne	a5,a2,.L9
	srli	a5,s1,2
	andi	a1,s1,12
.L10:
	bne	a1,s3,.L11
.L12:
	slli	s3,a5,2
	li	s7,4
.L15:
	bgtu	s1,s3,.L17
	lw	ra,44(sp)
	mv	a0,s0
	lw	s0,40(sp)
	lw	s1,36(sp)
	lw	s2,32(sp)
	lw	s3,28(sp)
	lw	s4,24(sp)
	lw	s5,20(sp)
	lw	s6,16(sp)
	lw	s7,12(sp)
	addi	sp,sp,48
	jr	ra
.L9:
	lw	a1,0(a5)
	lw	a0,0(a4)
 #APP
# 32 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 1, s0, a1, a0
# 0 "" 2
 #NO_APP
	lw	a1,4(a5)
	lw	a0,4(a4)
 #APP
# 32 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 1, s0, a1, a0
# 0 "" 2
 #NO_APP
	lw	a1,8(a5)
	lw	a0,8(a4)
	addi	a5,a5,16
 #APP
# 32 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 1, s0, a1, a0
# 0 "" 2
 #NO_APP
	addi	a4,a4,16
	lw	a1,-4(a5)
	lw	a0,-4(a4)
 #APP
# 32 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 1, s0, a1, a0
# 0 "" 2
 #NO_APP
	j	.L8
.L11:
	add	a4,a2,s3
	lw	a0,0(a4)
	add	a4,s3,a3
	add	a4,s4,a4
	lw	a4,0(a4)
	addi	s3,s3,4
 #APP
# 32 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 1, s0, a0, a4
# 0 "" 2
 #NO_APP
	j	.L10
.L7:
	li	a4,3
	li	a5,0
	bleu	s1,a4,.L12
	li	s5,4
	sub	s5,s5,s3
	mv	a1,s5
	mv	a0,s2
	call	pack
	addi	a4,s1,-4
	add	a4,a4,s3
	srli	a5,a4,2
	slli	a6,s5,3
	slli	s3,s3,3
	andi	a4,a4,-4
	li	a3,0
.L13:
	beq	a3,a4,.L12
	add	a2,s5,a3
	add	a2,s2,a2
	lw	a1,0(a2)
	sll	a2,a1,a6
	or	a2,a2,a0
	add	a0,s4,a3
	lw	a0,0(a0)
	addi	a3,a3,4
 #APP
# 32 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 1, s0, a2, a0
# 0 "" 2
 #NO_APP
	srl	a0,a1,s3
	j	.L13
.L17:
	sub	s5,s1,s3
	bleu	s5,s7,.L16
	li	s5,4
.L16:
	mv	a1,s5
	add	a0,s2,s3
	call	pack
	mv	s6,a0
	mv	a1,s5
	add	a0,s4,s3
	call	pack
	add	s3,s3,s5
 #APP
# 32 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 1, s0, s6, a0
# 0 "" 2
 #NO_APP
	j	.L15
	.size	fv_nn_v1_products, .-fv_nn_v1_products
	.section	.text.on_cpu,"ax",@progbits
	.align	2
	.type	on_cpu, @function
on_cpu:
	addi	sp,sp,-32
	lw	a4,4(a0)
	sw	s2,16(sp)
	lw	s2,0(a0)
	sub	a5,a2,a4
	sw	s6,0(sp)
	srai	a5,a5,2
	lw	s6,8(a0)
 #APP
# 29 "fault_v_isa.h" 1
	.insn r 0x0b, 1, 0, a5, a5, s6
# 0 "" 2
 #NO_APP
	add	s2,s2,a5
	lw	a5,12(a0)
	sw	s0,24(sp)
	sw	s1,20(sp)
	slli	a5,a5,2
	sw	s3,12(sp)
	sw	s4,8(sp)
	sw	s5,4(sp)
	sw	ra,28(sp)
	mv	s0,a0
	mv	s4,a1
	mv	s1,a2
	mv	s3,a3
	add	s5,a4,a5
.L24:
	bne	s1,s5,.L26
	lw	ra,28(sp)
	lw	s0,24(sp)
	lw	s1,20(sp)
	lw	s2,16(sp)
	lw	s3,12(sp)
	lw	s4,8(sp)
	lw	s5,4(sp)
	lw	s6,0(sp)
	addi	sp,sp,32
	jr	ra
.L26:
	mv	a2,s6
	mv	a1,s2
	mv	a0,s4
	call	fv_nn_v1_products
	lw	a4,20(s0)
	lw	a5,0(s1)
	lw	a3,16(s0)
 #APP
# 30 "fault_v_isa.h" 1
	.insn r 0x0b, 2, 0, a5, a0, a5
# 0 "" 2
 #NO_APP
	addi	s3,s3,1
 #APP
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a5, a5, a3
# 0 "" 2
 #NO_APP
	ble	a4,a5,.L25
	mv	a5,a4
.L25:
	sb	a5,-1(s3)
	addi	s1,s1,4
	add	s2,s2,s6
	j	.L24
	.size	on_cpu, .-on_cpu
	.section	.text.fv_nn_v1_run,"ax",@progbits
	.align	2
	.globl	fv_nn_v1_run
	.type	fv_nn_v1_run, @function
fv_nn_v1_run:
	lw	t3,8(a0)
	lw	a7,0(a0)
	li	a5,536870912
	or	a4,a1,t3
	or	a4,a4,a7
	andi	a4,a4,3
	mv	a3,a2
	addi	a5,a5,1024
	lw	a2,4(a0)
	bne	a4,zero,.L44
	li	a4,4096
	bgtu	t3,a4,.L44
	lw	a4,4(a5)
	andi	a4,a4,1
	bne	a4,zero,.L44
	lw	a4,12(a0)
	lui	t4,%hi(total)
	lw	t1,20(a0)
	lw	t6,16(a0)
	addi	a6,t4,%lo(total)
	sw	a1,8(a5)
	sw	a6,16(a5)
	srli	a6,t3,2
	sw	a6,20(a5)
	slli	a4,a4,2
	addi	a4,a4,-4
	sw	a7,12(a5)
	li	a6,1
	add	a4,a2,a4
	sw	a6,0(a5)
	mv	t5,t1
	li	t2,2
	li	t0,1
	bne	a2,a4,.L49
	li	a6,2
	li	a7,1
.L51:
	lw	a4,4(a5)
	bne	a4,a6,.L52
	lw	a5,%lo(total)(t4)
	lw	a4,0(a2)
 #APP
# 30 "fault_v_isa.h" 1
	.insn r 0x0b, 2, 0, a5, a5, a4
# 0 "" 2
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a5, a5, t6
# 0 "" 2
 #NO_APP
	ble	t1,a5,.L55
	mv	a5,t1
.L55:
	sb	a5,0(a3)
	ret
.L34:
	add	a7,a7,t3
.L31:
	lw	a6,4(a5)
	bne	a6,t2,.L32
.L48:
	lw	a6,%lo(total)(t4)
	sw	a7,12(a5)
	sw	t0,0(a5)
	lw	s0,0(a2)
	addi	a3,a3,1
 #APP
# 30 "fault_v_isa.h" 1
	.insn r 0x0b, 2, 0, a6, a6, s0
# 0 "" 2
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a6, a6, t6
# 0 "" 2
 #NO_APP
	ble	t1,a6,.L33
	mv	a6,t5
.L33:
	sb	a6,-1(a3)
	addi	a2,a2,4
	bne	a2,a4,.L34
	li	a6,2
	li	a7,1
.L35:
	lw	a4,4(a5)
	bne	a4,a6,.L36
	lw	a5,%lo(total)(t4)
	lw	a4,0(a2)
 #APP
# 30 "fault_v_isa.h" 1
	.insn r 0x0b, 2, 0, a5, a5, a4
# 0 "" 2
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a5, a5, t6
# 0 "" 2
 #NO_APP
	ble	t1,a5,.L40
	mv	a5,t1
.L40:
	lw	s0,12(sp)
	sb	a5,0(a3)
	addi	sp,sp,16
	jr	ra
.L32:
	beq	a6,t0,.L31
.L29:
	lw	s0,12(sp)
	addi	sp,sp,16
.L44:
	tail	on_cpu
.L36:
	beq	a4,a7,.L35
	j	.L29
.L49:
	add	a7,a7,t3
.L46:
	lw	a6,4(a5)
	bne	a6,t2,.L47
	addi	sp,sp,-16
	sw	s0,12(sp)
	j	.L48
.L47:
	beq	a6,t0,.L46
	j	.L44
.L52:
	beq	a4,a7,.L51
	j	.L44
	.size	fv_nn_v1_run, .-fv_nn_v1_run
	.section	.text.fv_nn_v1_filters,"ax",@progbits
	.align	2
	.globl	fv_nn_v1_filters
	.type	fv_nn_v1_filters, @function
fv_nn_v1_filters:
	addi	sp,sp,-32
	sw	ra,28(sp)
	sw	s0,24(sp)
	sw	a2,12(sp)
	sw	a4,4(sp)
	beq	a0,zero,.L86
	andi	a5,a0,3
	li	s0,1
	bne	a5,zero,.L61
	beq	a1,zero,.L61
	mv	a2,a3
	beq	a3,zero,.L61
	lw	a4,0(a0)
	beq	a4,zero,.L61
	lw	a5,4(a0)
	beq	a5,zero,.L61
	andi	a3,a5,3
	bne	a3,zero,.L61
	lw	a3,8(a0)
	li	a6,32768
	addi	a6,a6,-2
	addi	a7,a3,-1
	bgtu	a7,a6,.L61
	lw	a7,12(a0)
	addi	t1,a7,-1
	bgtu	t1,a6,.L61
	lw	s0,16(a0)
	srli	s0,s0,29
	bne	s0,zero,.L86
	lw	a6,12(sp)
	bne	a3,a6,.L86
	lw	a6,4(sp)
	bne	a7,a6,.L86
 #APP
# 29 "fault_v_isa.h" 1
	.insn r 0x0b, 1, 0, t1, a3, a7
# 0 "" 2
 #NO_APP
	bltu	a2,a1,.L63
	sub	t3,a2,a1
	sgtu	a3,a3,t3
.L64:
	bne	a3,zero,.L90
	bltu	a2,a4,.L65
	sub	a4,a2,a4
	sgtu	a4,t1,a4
.L66:
	bne	a4,zero,.L90
	bgtu	a5,a2,.L67
	slli	a7,a7,2
	sub	a5,a2,a5
	sgtu	a5,a7,a5
.L68:
	bne	a5,zero,.L90
	bgtu	a0,a2,.L69
	sub	a6,a2,a0
	sltiu	a6,a6,24
.L70:
	beq	a6,zero,.L91
.L90:
	li	s0,2
	j	.L61
.L63:
	sub	a3,a1,a2
	sgtu	a3,a7,a3
	j	.L64
.L65:
	sub	a4,a4,a2
	sgtu	a4,a6,a4
	j	.L66
.L67:
	sub	a5,a5,a2
	sgtu	a5,a6,a5
	j	.L68
.L69:
	sub	a5,a0,a2
	sgtu	a6,a6,a5
	j	.L70
.L91:
	call	fv_nn_v1_run
.L61:
	lw	ra,28(sp)
	mv	a0,s0
	lw	s0,24(sp)
	addi	sp,sp,32
	jr	ra
.L86:
	li	s0,1
	j	.L61
	.size	fv_nn_v1_filters, .-fv_nn_v1_filters
	.section	.bss.total,"aw",@nobits
	.align	2
	.type	total, @object
	.size	total, 4
total:
	.zero	4
	.ident	"GCC: (13.2.0-11ubuntu1+12) 13.2.0"
