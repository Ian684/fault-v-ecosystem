	.file	"model.c"
	.option nopic
	.option norelax
	.attribute arch, "rv32i2p1"
	.attribute unaligned_access, 0
	.attribute stack_align, 16
	.text
	.section	.text.repeat,"ax",@progbits
	.align	2
	.type	repeat, @function
repeat:
	or	a5,a0,a2
	or	a5,a5,a1
	andi	a5,a5,3
	add	a4,a0,a1
	bne	a5,zero,.L5
	andi	a1,a1,-4
	add	a1,a0,a1
.L3:
	lw	a4,0(a0)
	add	a5,a0,a2
	addi	a0,a0,4
	sw	a4,0(a5)
	bne	a0,a1,.L3
	ret
.L5:
	lb	a3,0(a0)
	add	a5,a0,a2
	addi	a0,a0,1
	sb	a3,0(a5)
	bne	a0,a4,.L5
	ret
	.size	repeat, .-repeat
	.section	.text.fv_native_load_parameters,"ax",@progbits
	.align	2
	.globl	fv_native_load_parameters
	.type	fv_native_load_parameters, @function
fv_native_load_parameters:
	lui	a0,%hi(conv0_weight)
	addi	sp,sp,-16
	li	a1,64
	addi	a0,a0,%lo(conv0_weight)
	sw	ra,12(sp)
	call	fv_native_read_block
	bne	a0,zero,.L10
.L12:
	li	a0,0
.L9:
	lw	ra,12(sp)
	addi	sp,sp,16
	jr	ra
.L10:
	lui	a0,%hi(conv0_bias)
	li	a1,32
	addi	a0,a0,%lo(conv0_bias)
	call	fv_native_read_block
	beq	a0,zero,.L12
	lui	a0,%hi(conv1_weight)
	li	a1,512
	addi	a0,a0,%lo(conv1_weight)
	call	fv_native_read_block
	beq	a0,zero,.L12
	lui	a0,%hi(conv1_bias)
	li	a1,64
	addi	a0,a0,%lo(conv1_bias)
	call	fv_native_read_block
	beq	a0,zero,.L12
	li	a1,1024
	li	a0,268500992
	call	fv_native_read_block
	beq	a0,zero,.L12
	lui	a0,%hi(conv2_bias)
	li	a1,64
	addi	a0,a0,%lo(conv2_bias)
	call	fv_native_read_block
	beq	a0,zero,.L12
	lui	a0,%hi(fc1_weight)
	li	a1,8192
	addi	a0,a0,%lo(fc1_weight)
	call	fv_native_read_block
	beq	a0,zero,.L12
	lui	a0,%hi(fc1_bias)
	li	a1,64
	addi	a0,a0,%lo(fc1_bias)
	call	fv_native_read_block
	beq	a0,zero,.L12
	lui	a0,%hi(fc2_weight)
	li	a1,48
	addi	a0,a0,%lo(fc2_weight)
	call	fv_native_read_block
	beq	a0,zero,.L12
	lui	a0,%hi(fc2_bias)
	li	a1,12
	addi	a0,a0,%lo(fc2_bias)
	call	fv_native_read_block
	snez	a0,a0
	j	.L9
	.size	fv_native_load_parameters, .-fv_native_load_parameters
	.section	.text.fv_native_run_stream,"ax",@progbits
	.align	2
	.globl	fv_native_run_stream
	.type	fv_native_run_stream, @function
fv_native_run_stream:
	addi	sp,sp,-112
	sw	ra,108(sp)
	sw	s0,104(sp)
	sw	s1,100(sp)
	sw	s2,96(sp)
	sw	s3,92(sp)
	sw	s4,88(sp)
	sw	s5,84(sp)
	sw	s6,80(sp)
	sw	s7,76(sp)
	sw	s8,72(sp)
	sw	s9,68(sp)
	sw	s10,64(sp)
	sw	s11,60(sp)
	sw	a5,8(sp)
	bne	a1,zero,.L39
.L41:
	li	a0,1
.L38:
	lw	ra,108(sp)
	lw	s0,104(sp)
	lw	s1,100(sp)
	lw	s2,96(sp)
	lw	s3,92(sp)
	lw	s4,88(sp)
	lw	s5,84(sp)
	lw	s6,80(sp)
	lw	s7,76(sp)
	lw	s8,72(sp)
	lw	s9,68(sp)
	lw	s10,64(sp)
	lw	s11,60(sp)
	addi	sp,sp,112
	jr	ra
.L39:
	mv	s7,a3
	beq	a3,zero,.L41
	lw	a5,8(sp)
	beq	a5,zero,.L41
	li	a5,687
	bleu	a2,a5,.L41
	li	a5,3
	bne	a4,a5,.L41
	li	a5,1023
	mv	s0,a0
	bleu	a0,a5,.L41
	andi	a5,a0,31
	bne	a5,zero,.L41
	mv	s2,a1
	li	a4,688
.L42:
	add	a3,s2,a5
	sb	zero,0(a3)
	addi	a5,a5,1
	bne	a5,a4,.L42
	addi	s11,s2,16
	addi	s10,s2,48
	addi	s9,s2,176
	li	s6,0
	li	s5,0
	li	s4,0
	li	s3,0
.L43:
	li	s8,2
	j	.L52
.L47:
	add	a5,s2,s5
	li	a1,4
	mv	a0,a5
	sw	a5,12(sp)
	call	fv_native_read_block
	beq	a0,zero,.L41
	add	a0,s2,s5
	li	a2,8
	li	a1,4
	call	repeat
	addi	s5,s5,4
	li	a5,8
	bne	s5,a5,.L44
	li	s5,0
.L44:
	lui	a5,%hi(layers)
	add	a2,s11,s4
	addi	a0,a5,%lo(layers)
	add	a1,s2,s5
	call	fv_nn_v1_run
	addi	s4,s4,8
	li	a5,32
	bne	s4,a5,.L45
	li	s4,0
.L45:
	addi	s1,s1,-1
	bne	s1,zero,.L47
	lui	a5,%hi(layers+24)
	addi	a0,a5,%lo(layers+24)
	add	a2,s10,s3
	add	a1,s11,s4
	call	fv_nn_v1_run
	add	a0,s10,s3
	li	a2,64
	li	a1,16
	call	repeat
	addi	s3,s3,16
	li	a5,64
	bne	s3,a5,.L48
	li	s3,0
.L48:
	li	a5,1
	beq	s8,a5,.L49
	li	s8,1
.L52:
	li	s1,4
	j	.L47
.L49:
	lui	a5,%hi(layers+48)
	add	a2,s9,s6
	addi	a0,a5,%lo(layers+48)
	add	a1,s10,s3
	call	fv_nn_v1_run
	addi	s6,s6,16
	li	a5,512
	beq	s6,a5,.L50
	mv	s1,s6
.L50:
	addi	s0,s0,-32
	beq	s0,zero,.L51
	mv	s6,s1
	j	.L43
.L51:
	bne	s1,zero,.L53
	lui	a0,%hi(dense)
	addi	a2,sp,32
	mv	a1,s9
	addi	a0,a0,%lo(dense)
	call	fv_nn_v1_run
.L54:
	lui	s1,%hi(fc2_weight)
	lui	s3,%hi(fc2_bias)
	addi	s1,s1,%lo(fc2_weight)
	addi	s3,s3,%lo(fc2_bias)
	li	s4,12
.L57:
	add	a5,s0,s3
	lw	s2,0(a5)
	mv	a1,s1
	li	a2,16
	addi	a0,sp,32
	call	fv_nn_v1_products
	add	a5,s7,s0
	add	s2,s2,a0
	sw	s2,0(a5)
	addi	s0,s0,4
	addi	s1,s1,16
	bne	s0,s4,.L57
	lw	a2,8(sp)
	mv	a0,s7
	li	a1,3
	call	fv_nn_argmax_i32
	j	.L38
.L53:
	lui	s6,%hi(fc1_bias)
	lui	s5,%hi(fc1_weight)
	li	s3,512
	li	s11,1654784
	addi	s6,s6,%lo(fc1_bias)
	li	s10,0
	addi	s5,s5,%lo(fc1_weight)
	sub	s3,s3,s1
	add	s8,s9,s1
	addi	s11,s11,898
	li	s4,16
.L56:
	lw	s2,0(s6)
	mv	a2,s3
	mv	a1,s5
	mv	a0,s8
	call	fv_nn_v1_products
	add	s2,s2,a0
	mv	a2,s1
	add	a1,s5,s3
	mv	a0,s9
	call	fv_nn_v1_products
	addi	a5,sp,32
	add	a0,s2,a0
	add	a4,a5,s10
 #APP
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a0, a0, s11
# 0 "" 2
 #NO_APP
	bge	a0,zero,.L55
	li	a0,0
.L55:
	sb	a0,0(a4)
	addi	s10,s10,1
	addi	s5,s5,512
	addi	s6,s6,4
	bne	s10,s4,.L56
	j	.L54
	.size	fv_native_run_stream, .-fv_native_run_stream
	.section	.rodata.dense,"a"
	.align	2
	.type	dense, @object
	.size	dense, 24
dense:
	.word	fc1_weight
	.word	fc1_bias
	.word	512
	.word	16
	.word	1655682
	.word	0
	.section	.rodata.layers,"a"
	.align	2
	.type	layers, @object
	.size	layers, 72
layers:
	.word	conv0_weight
	.word	conv0_bias
	.word	8
	.word	8
	.word	1460122
	.word	0
	.word	conv1_weight
	.word	conv1_bias
	.word	32
	.word	16
	.word	1394135
	.word	0
	.word	268500992
	.word	conv2_bias
	.word	64
	.word	16
	.word	1461633
	.word	0
	.section	.bss.fc2_bias,"aw",@nobits
	.align	2
	.type	fc2_bias, @object
	.size	fc2_bias, 12
fc2_bias:
	.zero	12
	.section	.bss.fc2_weight,"aw",@nobits
	.align	2
	.type	fc2_weight, @object
	.size	fc2_weight, 48
fc2_weight:
	.zero	48
	.section	.bss.fc1_bias,"aw",@nobits
	.align	2
	.type	fc1_bias, @object
	.size	fc1_bias, 64
fc1_bias:
	.zero	64
	.section	.bss.fc1_weight,"aw",@nobits
	.align	2
	.type	fc1_weight, @object
	.size	fc1_weight, 8192
fc1_weight:
	.zero	8192
	.section	.bss.conv2_bias,"aw",@nobits
	.align	2
	.type	conv2_bias, @object
	.size	conv2_bias, 64
conv2_bias:
	.zero	64
	.section	.bss.conv1_bias,"aw",@nobits
	.align	2
	.type	conv1_bias, @object
	.size	conv1_bias, 64
conv1_bias:
	.zero	64
	.section	.bss.conv1_weight,"aw",@nobits
	.align	2
	.type	conv1_weight, @object
	.size	conv1_weight, 512
conv1_weight:
	.zero	512
	.section	.bss.conv0_bias,"aw",@nobits
	.align	2
	.type	conv0_bias, @object
	.size	conv0_bias, 32
conv0_bias:
	.zero	32
	.section	.bss.conv0_weight,"aw",@nobits
	.align	2
	.type	conv0_weight, @object
	.size	conv0_weight, 64
conv0_weight:
	.zero	64
	.ident	"GCC: (13.2.0-11ubuntu1+12) 13.2.0"
