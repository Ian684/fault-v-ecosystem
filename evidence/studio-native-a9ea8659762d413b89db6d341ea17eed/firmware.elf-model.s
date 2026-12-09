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
	li	a1,512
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
	li	a1,64
	addi	a0,a0,%lo(conv0_bias)
	call	fv_native_read_block
	beq	a0,zero,.L4
	li	a1,4096
	addi	a1,a1,-1024
	li	a0,268500992
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(conv1_bias)
	li	a1,96
	addi	a0,a0,%lo(conv1_bias)
	call	fv_native_read_block
	beq	a0,zero,.L4
	li	a1,4096
	lui	a0,%hi(conv2_weight)
	addi	a1,a1,-1024
	addi	a0,a0,%lo(conv2_weight)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(conv2_bias)
	li	a1,64
	addi	a0,a0,%lo(conv2_bias)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(fc1_weight)
	li	a1,8192
	addi	a0,a0,%lo(fc1_weight)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(fc1_bias)
	li	a1,64
	addi	a0,a0,%lo(fc1_bias)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(fc2_weight)
	li	a1,160
	addi	a0,a0,%lo(fc2_weight)
	call	fv_native_read_block
	beq	a0,zero,.L4
	lui	a0,%hi(fc2_bias)
	li	a1,40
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
	addi	sp,sp,-192
	sw	ra,188(sp)
	sw	s0,184(sp)
	sw	s1,180(sp)
	sw	s2,176(sp)
	sw	s3,172(sp)
	sw	s4,168(sp)
	sw	s5,164(sp)
	sw	s6,160(sp)
	sw	s7,156(sp)
	sw	s8,152(sp)
	sw	s9,148(sp)
	sw	s10,144(sp)
	sw	s11,140(sp)
	sw	a0,20(sp)
	sw	a3,12(sp)
	sw	a5,28(sp)
	bne	a1,zero,.L31
.L33:
	li	a0,1
.L30:
	lw	ra,188(sp)
	lw	s0,184(sp)
	lw	s1,180(sp)
	lw	s2,176(sp)
	lw	s3,172(sp)
	lw	s4,168(sp)
	lw	s5,164(sp)
	lw	s6,160(sp)
	lw	s7,156(sp)
	lw	s8,152(sp)
	lw	s9,148(sp)
	lw	s10,144(sp)
	lw	s11,140(sp)
	addi	sp,sp,192
	jr	ra
.L31:
	lw	a5,12(sp)
	beq	a5,zero,.L33
	lw	a5,28(sp)
	beq	a5,zero,.L33
	li	a5,863
	bleu	a2,a5,.L33
	li	a5,10
	bne	a4,a5,.L33
	lw	a4,20(sp)
	li	a5,8192
	bltu	a4,a5,.L33
	andi	s5,a4,255
	bne	s5,zero,.L33
	mv	s0,a1
	li	a5,0
	li	a4,864
.L34:
	add	a3,s0,a5
	sb	zero,0(a3)
	addi	a5,a5,1
	bne	a5,a4,.L34
	lui	a5,%hi(layers)
	addi	a5,a5,%lo(layers)
	sw	zero,96(sp)
	sw	zero,100(sp)
	sw	zero,104(sp)
	sw	zero,108(sp)
	sw	zero,84(sp)
	sw	zero,88(sp)
	sw	zero,92(sp)
	li	s11,0
	sw	a5,44(sp)
.L38:
	lw	a0,96(sp)
	add	a0,s0,a0
	call	fv_native_read_sample
	beq	a0,zero,.L33
	li	s1,0
.L46:
	lw	a5,44(sp)
	slli	a6,s1,3
	sub	a6,a6,s1
	slli	a6,a6,2
	addi	a4,sp,84
	add	s9,a6,a5
	slli	a5,s1,2
	add	s2,a4,a5
	lui	a4,%hi(ring_offsets)
	addi	a4,a4,%lo(ring_offsets)
	add	s10,a5,a4
	addi	a4,sp,96
	add	s3,a4,a5
.L45:
	li	a5,3
	beq	s1,a5,.L48
	lw	a5,0(s3)
	lw	s7,16(s9)
	addi	s4,a5,1
	mv	a4,s4
	bne	s4,s7,.L36
	li	a4,0
.L36:
	sw	a4,0(s3)
	lw	a4,0(s2)
	lw	a3,20(s9)
	addi	a4,a4,1
	sw	a4,0(s2)
	beq	a4,a3,.L37
.L48:
	lw	a5,20(sp)
	addi	s11,s11,1
	bne	a5,s11,.L38
	lui	a4,%hi(hidden_quant)
	lw	s4,%lo(hidden_quant)(a4)
	lui	s2,%hi(fc1_bias)
	lui	s1,%hi(fc1_weight)
	addi	s2,s2,%lo(fc1_bias)
	li	s8,0
	addi	s1,s1,%lo(fc1_weight)
	li	s7,16
	li	s10,32
	addi	s3,sp,112
.L54:
	lw	a3,0(s2)
	lw	s11,108(sp)
	addi	a2,s1,512
.L49:
	slli	s6,s11,4
	add	s6,s0,s6
	li	a4,0
.L50:
	add	a0,s1,a4
	lb	a1,352(s6)
	lb	a0,0(a0)
	sw	a2,24(sp)
	sw	a3,20(sp)
	sw	a4,16(sp)
	call	__mulsi3
	lw	a4,16(sp)
	lw	a3,20(sp)
	lw	a2,24(sp)
	addi	a4,a4,1
	add	a3,a3,a0
	addi	s6,s6,1
	bne	a4,s7,.L50
	addi	s11,s11,1
	addi	s1,s1,16
	bne	s11,s10,.L51
	li	s11,0
.L51:
	bne	s1,a2,.L49
	mv	a0,a3
	addi	a2,sp,68
	mv	a1,s4
	sw	s4,76(sp)
	sb	zero,68(sp)
	call	fv_nn_requantize
	lbu	a4,68(sp)
	mv	a3,a4
	slli	a4,a4,24
	srai	a4,a4,24
	bge	a4,zero,.L53
	li	a3,0
.L53:
	add	a4,s3,s8
	sb	a3,0(a4)
	addi	s8,s8,1
	addi	s2,s2,4
	bne	s8,s7,.L54
	lui	s0,%hi(fc2_weight)
	lui	s1,%hi(fc2_bias)
	addi	s0,s0,%lo(fc2_weight)
	li	s2,16
	addi	s1,s1,%lo(fc2_bias)
	li	s6,40
.L56:
	lw	a5,12(sp)
	add	a4,s5,s1
	lw	a4,0(a4)
	add	a5,a5,s5
	mv	a2,s0
	li	a3,16
	mv	a0,s3
	li	a1,16
	sw	s3,68(sp)
	sw	s2,72(sp)
	sw	s0,76(sp)
	sw	s2,80(sp)
	call	fv_nn_dot
	bne	a0,zero,.L30
	addi	s5,s5,4
	addi	s0,s0,16
	bne	s5,s6,.L56
	lw	a5,12(sp)
	lw	a2,28(sp)
	lw	a0,12(sp)
	sw	a5,76(sp)
	li	a1,10
	li	a5,10
	sw	a5,80(sp)
	call	fv_nn_argmax_i32
	j	.L30
.L37:
	lw	a4,0(s10)
	lw	a1,12(s9)
	lw	a0,4(s3)
	add	a5,s0,a4
	sw	a5,16(sp)
	sw	zero,0(s2)
	addi	a5,s1,1
	sw	a5,36(sp)
	call	__mulsi3
	lw	a4,4(s10)
	lw	a1,8(s9)
	lw	s8,0(s9)
	add	a5,a0,a4
	mv	a0,s7
	sw	a5,40(sp)
	sw	a1,32(sp)
	call	__mulsi3
	sw	a0,24(sp)
	li	s6,0
	beq	s4,s7,.L40
	lw	a1,32(sp)
	mv	a0,s4
	call	__mulsi3
	mv	s6,a0
.L40:
	lw	a5,24(sp)
	li	s4,0
	sub	s7,a5,s6
	lw	a5,16(sp)
	add	a5,a5,s6
	sw	a5,32(sp)
.L41:
	lw	a5,12(s9)
	bltu	s4,a5,.L44
	li	a5,2
	addi	s9,s9,28
	addi	s2,s2,4
	addi	s10,s10,4
	addi	s3,s3,4
	bne	s1,a5,.L59
	lw	a5,108(sp)
	li	a4,32
	li	s1,3
	addi	a5,a5,1
	sw	a5,108(sp)
	bne	a5,a4,.L46
	sw	zero,108(sp)
	j	.L46
.L44:
	lw	a5,32(sp)
	lw	a4,4(s9)
	sw	zero,56(sp)
	sw	a5,112(sp)
	slli	a5,s4,2
	add	a4,a4,a5
	lw	a4,0(a4)
	lw	a0,32(sp)
	addi	a5,sp,56
	mv	a2,s8
	mv	a3,s7
	mv	a1,s7
	sw	s7,116(sp)
	sw	s8,76(sp)
	sw	s7,80(sp)
	call	fv_nn_dot
	beq	s6,zero,.L42
	lw	a5,16(sp)
	lw	a4,56(sp)
	lw	a0,16(sp)
	sw	a5,68(sp)
	add	a2,s8,s7
	addi	a5,sp,56
	mv	a3,s6
	mv	a1,s6
	sw	s6,72(sp)
	sw	a2,60(sp)
	sw	s6,64(sp)
	call	fv_nn_dot
.L42:
	lw	a1,24(s9)
	lw	a0,56(sp)
	addi	a2,sp,60
	sw	a1,68(sp)
	sb	zero,60(sp)
	call	fv_nn_requantize
	lbu	a5,60(sp)
	mv	a4,a5
	slli	a5,a5,24
	srai	a5,a5,24
	bge	a5,zero,.L43
	li	a4,0
.L43:
	lw	a5,40(sp)
	add	a5,a5,s4
	add	a5,s0,a5
	sb	a4,0(a5)
	lw	a5,24(sp)
	addi	s4,s4,1
	add	s8,s8,a5
	j	.L41
.L59:
	lw	s1,36(sp)
	j	.L45
	.size	fv_native_run_stream, .-fv_native_run_stream
	.section	.rodata.hidden_quant,"a"
	.align	2
	.type	hidden_quant, @object
	.size	hidden_quant, 4
hidden_quant:
	.half	19604
	.byte	22
	.byte	0
	.section	.rodata.ring_offsets,"a"
	.align	2
	.type	ring_offsets, @object
	.size	ring_offsets, 16
ring_offsets:
	.word	0
	.word	32
	.word	160
	.word	352
	.section	.rodata.layers,"a"
	.align	2
	.type	layers, @object
	.size	layers, 84
layers:
	.word	conv0_weight
	.word	conv0_bias
	.word	1
	.word	16
	.word	32
	.word	8
	.half	19166
	.byte	23
	.byte	0
	.word	268500992
	.word	conv1_bias
	.word	16
	.word	24
	.word	8
	.word	4
	.half	27291
	.byte	23
	.byte	0
	.word	conv2_weight
	.word	conv2_bias
	.word	24
	.word	16
	.word	8
	.word	8
	.half	18896
	.byte	21
	.byte	0
	.section	.bss.fc2_bias,"aw",@nobits
	.align	2
	.type	fc2_bias, @object
	.size	fc2_bias, 40
fc2_bias:
	.zero	40
	.section	.bss.fc2_weight,"aw",@nobits
	.align	2
	.type	fc2_weight, @object
	.size	fc2_weight, 160
fc2_weight:
	.zero	160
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
	.section	.bss.conv2_weight,"aw",@nobits
	.align	2
	.type	conv2_weight, @object
	.size	conv2_weight, 3072
conv2_weight:
	.zero	3072
	.section	.bss.conv1_bias,"aw",@nobits
	.align	2
	.type	conv1_bias, @object
	.size	conv1_bias, 96
conv1_bias:
	.zero	96
	.section	.bss.conv0_bias,"aw",@nobits
	.align	2
	.type	conv0_bias, @object
	.size	conv0_bias, 64
conv0_bias:
	.zero	64
	.section	.bss.conv0_weight,"aw",@nobits
	.align	2
	.type	conv0_weight, @object
	.size	conv0_weight, 512
conv0_weight:
	.zero	512
	.ident	"GCC: (13.2.0-11ubuntu1+12) 13.2.0"
