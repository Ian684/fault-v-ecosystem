	.file	"model.c"
	.option nopic
	.option norelax
	.attribute arch, "rv32i2p1"
	.attribute unaligned_access, 0
	.attribute stack_align, 16
	.text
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
	bne	a0,zero,.L2
.L4:
	li	a0,0
.L1:
	lw	ra,12(sp)
	addi	sp,sp,16
	jr	ra
.L2:
	lui	a0,%hi(conv0_bias)
	li	a1,32
	addi	a0,a0,%lo(conv0_bias)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(conv1_weight)
	li	a1,512
	addi	a0,a0,%lo(conv1_weight)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(conv1_bias)
	li	a1,64
	addi	a0,a0,%lo(conv1_bias)
	call	fv_native_read_block
	beq	a0,zero,.L4
	li	a1,1024
	li	a0,268500992
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(conv2_bias)
	li	a1,64
	addi	a0,a0,%lo(conv2_bias)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(fc1_weight)
	li	a1,256
	addi	a0,a0,%lo(fc1_weight)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(fc1_bias)
	li	a1,64
	addi	a0,a0,%lo(fc1_bias)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(fc2_weight)
	li	a1,48
	addi	a0,a0,%lo(fc2_weight)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(fc2_bias)
	li	a1,12
	addi	a0,a0,%lo(fc2_bias)
	call	fv_native_read_block
	snez	a0,a0
	j	.L1
	.size	fv_native_load_parameters, .-fv_native_load_parameters
	.globl	__mulsi3
	.section	.text.fv_native_run_stream,"ax",@progbits
	.align	2
	.globl	fv_native_run_stream
	.type	fv_native_run_stream, @function
fv_native_run_stream:
	addi	sp,sp,-240
	sw	ra,236(sp)
	sw	s0,232(sp)
	sw	s1,228(sp)
	sw	s2,224(sp)
	sw	s3,220(sp)
	sw	s4,216(sp)
	sw	s5,212(sp)
	sw	s6,208(sp)
	sw	s7,204(sp)
	sw	s8,200(sp)
	sw	s9,196(sp)
	sw	s10,192(sp)
	sw	s11,188(sp)
	sw	a0,16(sp)
	sw	a3,8(sp)
	sw	a4,20(sp)
	sw	a5,28(sp)
	bne	a1,zero,.L31
.L33:
	li	a0,1
.L30:
	lw	ra,236(sp)
	lw	s0,232(sp)
	lw	s1,228(sp)
	lw	s2,224(sp)
	lw	s3,220(sp)
	lw	s4,216(sp)
	lw	s5,212(sp)
	lw	s6,208(sp)
	lw	s7,204(sp)
	lw	s8,200(sp)
	lw	s9,196(sp)
	lw	s10,192(sp)
	lw	s11,188(sp)
	addi	sp,sp,240
	jr	ra
.L31:
	lw	a5,8(sp)
	beq	a5,zero,.L33
	lw	a5,28(sp)
	beq	a5,zero,.L33
	li	a5,615
	bleu	a2,a5,.L33
	lw	a4,20(sp)
	li	a5,3
	bne	a4,a5,.L33
	lw	a4,16(sp)
	li	a5,1023
	bleu	a4,a5,.L33
	andi	s4,a4,31
	bne	s4,zero,.L33
	mv	s0,a1
	li	a5,0
	li	a4,616
.L34:
	add	a3,s0,a5
	sb	zero,0(a3)
	addi	a5,a5,1
	bne	a5,a4,.L34
	lui	a5,%hi(layers)
	addi	a5,a5,%lo(layers)
	sw	zero,80(sp)
	sw	zero,84(sp)
	sw	zero,88(sp)
	sw	zero,92(sp)
	sw	zero,68(sp)
	sw	zero,72(sp)
	sw	zero,76(sp)
	li	s11,0
	sw	a5,44(sp)
.L38:
	lw	a0,80(sp)
	add	a0,s0,a0
	call	fv_native_read_sample
	beq	a0,zero,.L33
	li	s9,0
.L46:
	lw	a5,44(sp)
	slli	a6,s9,3
	sub	a6,a6,s9
	slli	a6,a6,2
	addi	a4,sp,68
	add	s3,a6,a5
	slli	a5,s9,2
	add	s1,a4,a5
	lui	a4,%hi(ring_offsets)
	addi	a4,a4,%lo(ring_offsets)
	add	s10,a5,a4
	addi	a4,sp,80
	add	s2,a4,a5
.L45:
	li	a5,3
	beq	s9,a5,.L48
	lw	a5,0(s2)
	lw	s7,16(s3)
	addi	s5,a5,1
	mv	a4,s5
	bne	s5,s7,.L36
	li	a4,0
.L36:
	sw	a4,0(s2)
	lw	a4,0(s1)
	lw	a3,20(s3)
	addi	a4,a4,1
	sw	a4,0(s1)
	beq	a4,a3,.L37
.L48:
	lw	a5,16(sp)
	addi	s11,s11,1
	bne	a5,s11,.L38
	addi	s0,s0,512
	addi	a3,sp,112
	li	a2,104
	li	a1,120
.L39:
	addi	a5,s0,-512
	li	a4,0
.L49:
	lb	a0,104(a5)
	addi	a5,a5,16
	add	a4,a4,a0
	bne	a5,s0,.L49
	sw	a4,0(a3)
	addi	a2,a2,1
	addi	a3,a3,4
	addi	s0,a5,1
	bne	a2,a1,.L39
	lui	a5,%hi(hidden_quant)
	lw	s8,%lo(hidden_quant)(a5)
	lui	s0,%hi(fc1_bias)
	lui	s1,%hi(fc1_weight)
	addi	s0,s0,%lo(fc1_bias)
	li	s2,0
	addi	s1,s1,%lo(fc1_weight)
	li	s7,16
	addi	s5,sp,96
.L53:
	lw	s10,0(s0)
	addi	s11,sp,112
	li	s6,0
.L51:
	add	a5,s1,s6
	lw	a1,0(s11)
	lb	a0,0(a5)
	addi	s6,s6,1
	addi	s11,s11,4
	call	__mulsi3
	add	s10,s10,a0
	bne	s6,s7,.L51
	addi	a2,sp,52
	mv	a1,s8
	mv	a0,s10
	sw	s8,60(sp)
	sb	zero,52(sp)
	call	fv_nn_requantize
	lbu	a5,52(sp)
	addi	s1,s1,16
	mv	a4,a5
	slli	a5,a5,24
	srai	a5,a5,24
	bge	a5,zero,.L52
	li	a4,0
.L52:
	add	a5,s5,s2
	sb	a4,0(a5)
	addi	s2,s2,1
	addi	s0,s0,4
	bne	s2,s7,.L53
	lui	s0,%hi(fc2_weight)
	lui	s1,%hi(fc2_bias)
	addi	s0,s0,%lo(fc2_weight)
	li	s2,16
	addi	s1,s1,%lo(fc2_bias)
	li	s6,12
.L55:
	lw	a5,8(sp)
	add	a4,s4,s1
	lw	a4,0(a4)
	add	a5,a5,s4
	mv	a2,s0
	li	a3,16
	mv	a0,s5
	li	a1,16
	sw	s5,52(sp)
	sw	s2,56(sp)
	sw	s0,60(sp)
	sw	s2,64(sp)
	call	fv_nn_dot
	bne	a0,zero,.L30
	addi	s4,s4,4
	addi	s0,s0,16
	bne	s4,s6,.L55
	lw	a5,8(sp)
	lw	a2,28(sp)
	lw	a0,8(sp)
	sw	a5,60(sp)
	li	a1,3
	li	a5,3
	sw	a5,64(sp)
	call	fv_nn_argmax_i32
	j	.L30
.L37:
	lw	a4,0(s10)
	lw	a1,12(s3)
	lw	a0,4(s2)
	add	a5,s0,a4
	sw	a5,12(sp)
	sw	zero,0(s1)
	addi	a5,s9,1
	sw	a5,36(sp)
	call	__mulsi3
	lw	a4,4(s10)
	lw	a1,8(s3)
	lw	s8,0(s3)
	add	a5,a0,a4
	mv	a0,s7
	sw	a5,40(sp)
	sw	a1,32(sp)
	call	__mulsi3
	sw	a0,24(sp)
	li	s6,0
	beq	s5,s7,.L40
	lw	a1,32(sp)
	mv	a0,s5
	call	__mulsi3
	mv	s6,a0
.L40:
	lw	a5,24(sp)
	li	s5,0
	sub	s7,a5,s6
	lw	a5,12(sp)
	add	a5,a5,s6
	sw	a5,32(sp)
.L41:
	lw	a5,12(s3)
	bltu	s5,a5,.L44
	li	a5,2
	addi	s3,s3,28
	addi	s1,s1,4
	addi	s10,s10,4
	addi	s2,s2,4
	bne	s9,a5,.L58
	lw	a5,92(sp)
	li	a4,32
	lw	s9,20(sp)
	addi	a5,a5,1
	sw	a5,92(sp)
	bne	a5,a4,.L46
	sw	zero,92(sp)
	j	.L46
.L44:
	lw	a5,32(sp)
	lw	a4,4(s3)
	sw	zero,48(sp)
	sw	a5,112(sp)
	slli	a5,s5,2
	add	a4,a4,a5
	lw	a4,0(a4)
	lw	a0,32(sp)
	addi	a5,sp,48
	mv	a2,s8
	mv	a3,s7
	mv	a1,s7
	sw	s7,116(sp)
	sw	s8,96(sp)
	sw	s7,100(sp)
	call	fv_nn_dot
	beq	s6,zero,.L42
	lw	a5,12(sp)
	lw	a4,48(sp)
	lw	a0,12(sp)
	sw	a5,60(sp)
	add	a2,s8,s7
	addi	a5,sp,48
	mv	a3,s6
	mv	a1,s6
	sw	s6,64(sp)
	sw	a2,52(sp)
	sw	s6,56(sp)
	call	fv_nn_dot
.L42:
	lw	a1,24(s3)
	lw	a0,48(sp)
	addi	a2,sp,52
	sw	a1,60(sp)
	sb	zero,52(sp)
	call	fv_nn_requantize
	lbu	a5,52(sp)
	mv	a4,a5
	slli	a5,a5,24
	srai	a5,a5,24
	bge	a5,zero,.L43
	li	a4,0
.L43:
	lw	a5,40(sp)
	add	a5,a5,s5
	add	a5,s0,a5
	sb	a4,0(a5)
	lw	a5,24(sp)
	addi	s5,s5,1
	add	s8,s8,a5
	j	.L41
.L58:
	lw	s9,36(sp)
	j	.L45
	.size	fv_native_run_stream, .-fv_native_run_stream
	.section	.rodata.hidden_quant,"a"
	.align	2
	.type	hidden_quant, @object
	.size	hidden_quant, 4
hidden_quant:
	.half	21370
	.byte	24
	.byte	0
	.section	.rodata.ring_offsets,"a"
	.align	2
	.type	ring_offsets, @object
	.size	ring_offsets, 16
ring_offsets:
	.word	0
	.word	8
	.word	40
	.word	104
	.section	.rodata.layers,"a"
	.align	2
	.type	layers, @object
	.size	layers, 84
layers:
	.word	conv0_weight
	.word	conv0_bias
	.word	1
	.word	8
	.word	8
	.word	4
	.half	20891
	.byte	23
	.byte	0
	.word	conv1_weight
	.word	conv1_bias
	.word	8
	.word	16
	.word	4
	.word	4
	.half	21479
	.byte	23
	.byte	0
	.word	268500992
	.word	conv2_bias
	.word	16
	.word	16
	.word	4
	.word	2
	.half	23523
	.byte	22
	.byte	0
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
	.size	fc1_weight, 256
fc1_weight:
	.zero	256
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
