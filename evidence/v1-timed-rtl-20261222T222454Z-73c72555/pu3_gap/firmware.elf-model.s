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
	li	a1,256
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
	addi	sp,sp,-160
	sw	ra,156(sp)
	sw	s0,152(sp)
	sw	s1,148(sp)
	sw	s2,144(sp)
	sw	s3,140(sp)
	sw	s4,136(sp)
	sw	s5,132(sp)
	sw	s6,128(sp)
	sw	s7,124(sp)
	sw	s8,120(sp)
	sw	s9,116(sp)
	sw	s10,112(sp)
	sw	s11,108(sp)
	sw	a5,12(sp)
	bne	a1,zero,.L39
.L41:
	li	a0,1
.L38:
	lw	ra,156(sp)
	lw	s0,152(sp)
	lw	s1,148(sp)
	lw	s2,144(sp)
	lw	s3,140(sp)
	lw	s4,136(sp)
	lw	s5,132(sp)
	lw	s6,128(sp)
	lw	s7,124(sp)
	lw	s8,120(sp)
	lw	s9,116(sp)
	lw	s10,112(sp)
	lw	s11,108(sp)
	addi	sp,sp,160
	jr	ra
.L39:
	mv	s1,a3
	beq	a3,zero,.L41
	lw	a5,12(sp)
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
	mv	s7,a1
	li	a4,688
.L42:
	add	a3,s7,a5
	sb	zero,0(a3)
	addi	a5,a5,1
	bne	a5,a4,.L42
	addi	s9,s7,16
	addi	s10,s7,48
	li	s5,0
	li	s4,0
	li	s3,0
	li	s2,0
.L43:
	li	s8,2
	j	.L52
.L47:
	add	s11,s7,s2
	li	a1,4
	mv	a0,s11
	call	fv_native_read_block
	beq	a0,zero,.L41
	li	a2,8
	li	a1,4
	mv	a0,s11
	call	repeat
	addi	s2,s2,4
	li	a5,8
	bne	s2,a5,.L44
	li	s2,0
.L44:
	lui	a5,%hi(layers)
	add	a2,s9,s3
	addi	a0,a5,%lo(layers)
	add	a1,s7,s2
	call	fv_nn_v1_run
	addi	s3,s3,8
	li	a5,32
	bne	s3,a5,.L45
	li	s3,0
.L45:
	addi	s6,s6,-1
	bne	s6,zero,.L47
	lui	a5,%hi(layers+24)
	add	s11,s10,s4
	addi	a0,a5,%lo(layers+24)
	mv	a2,s11
	add	a1,s9,s3
	call	fv_nn_v1_run
	li	a2,64
	li	a1,16
	mv	a0,s11
	call	repeat
	addi	s4,s4,16
	li	a5,64
	bne	s4,a5,.L48
	li	s4,0
.L48:
	li	a5,1
	beq	s8,a5,.L49
	li	s8,1
.L52:
	li	s6,4
	j	.L47
.L49:
	lui	a5,%hi(layers+48)
	addi	a2,s5,176
	addi	a0,a5,%lo(layers+48)
	add	a2,s7,a2
	add	a1,s10,s4
	call	fv_nn_v1_run
	addi	s5,s5,16
	li	a5,512
	beq	s5,a5,.L50
	mv	s6,s5
.L50:
	addi	s0,s0,-32
	bne	s0,zero,.L62
	addi	a2,sp,32
	li	a5,0
	addi	a0,s7,512
	li	a7,16
.L51:
	add	a4,s7,a5
	li	a3,0
	add	a1,a0,a5
.L53:
	lb	t1,176(a4)
	addi	a4,a4,16
	add	a3,a3,t1
	bne	a1,a4,.L53
	sw	a3,0(a2)
	addi	a5,a5,1
	addi	a2,a2,4
	bne	a5,a7,.L51
	lui	a4,%hi(fc1_bias)
	lui	a3,%hi(fc1_weight)
	li	a0,1593344
	addi	a4,a4,%lo(fc1_bias)
	li	a2,0
	addi	a3,a3,%lo(fc1_weight)
	li	a7,16
	addi	a0,a0,890
.L57:
	lw	a5,0(a4)
	addi	a6,sp,32
	li	a1,0
.L55:
	add	t3,a3,a1
	addi	a1,a1,1
	lw	t1,0(a6)
	lb	t3,0(t3)
	addi	a6,a6,4
 #APP
# 33 "fault_v_isa.h" 1
	.insn r 0x0b, 1, 1, a5, t1, t3
# 0 "" 2
 #NO_APP
	bne	a1,a7,.L55
	addi	a1,a2,16
	addi	a3,a3,16
	add	a1,a1,sp
 #APP
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a5, a5, a0
# 0 "" 2
 #NO_APP
	bge	a5,zero,.L56
	li	a5,0
.L56:
	sb	a5,0(a1)
	addi	a2,a2,1
	addi	a4,a4,4
	bne	a2,a7,.L57
	lui	s2,%hi(fc2_weight)
	lui	s4,%hi(fc2_bias)
	addi	s2,s2,%lo(fc2_weight)
	addi	s4,s4,%lo(fc2_bias)
	li	s5,12
.L58:
	add	a5,s0,s4
	lw	s3,0(a5)
	mv	a1,s2
	li	a2,16
	addi	a0,sp,16
	call	fv_nn_v1_products
	add	a5,s1,s0
	add	s3,s3,a0
	sw	s3,0(a5)
	addi	s0,s0,4
	addi	s2,s2,16
	bne	s0,s5,.L58
	lw	a2,12(sp)
	li	a5,3
	mv	a0,s1
	li	a1,3
	sw	s1,32(sp)
	sw	a5,36(sp)
	call	fv_nn_argmax_i32
	j	.L38
.L62:
	mv	s5,s6
	j	.L43
	.size	fv_native_run_stream, .-fv_native_run_stream
	.section	.rodata.layers,"a"
	.align	2
	.type	layers, @object
	.size	layers, 72
layers:
	.word	conv0_weight
	.word	conv0_bias
	.word	8
	.word	8
	.word	1528219
	.word	0
	.word	conv1_weight
	.word	conv1_bias
	.word	32
	.word	16
	.word	1528807
	.word	0
	.word	268500992
	.word	conv2_bias
	.word	64
	.word	16
	.word	1465315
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
