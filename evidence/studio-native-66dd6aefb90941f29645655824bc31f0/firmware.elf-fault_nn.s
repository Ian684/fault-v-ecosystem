	.file	"fault_nn.c"
	.option nopic
	.option norelax
	.attribute arch, "rv32i2p1"
	.attribute unaligned_access, 0
	.attribute stack_align, 16
	.text
	.globl	__udivsi3
	.globl	__mulsi3
	.section	.text.valid_tensor,"ax",@progbits
	.align	2
	.type	valid_tensor, @function
valid_tensor:
	addi	sp,sp,-32
	sw	s3,12(sp)
	lw	s3,0(a0)
	sw	ra,28(sp)
	sw	s0,24(sp)
	sw	s1,20(sp)
	sw	s2,16(sp)
	sw	s4,8(sp)
	sw	s5,4(sp)
	li	a5,0
	beq	s3,zero,.L1
	lw	s1,4(a0)
	li	a5,0
	beq	s1,zero,.L1
	lw	s2,8(a0)
	beq	s2,zero,.L1
	lw	s0,12(a0)
	beq	s0,zero,.L1
	lw	s5,16(a0)
	beq	s5,zero,.L1
	lw	s4,20(a0)
	beq	s4,zero,.L1
	lw	a3,28(a0)
	li	a4,3
	bgtu	a3,a4,.L1
	addi	s1,s1,-1
	mv	a1,s5
	mv	a0,s1
	call	__udivsi3
	addi	s2,s2,-1
	li	a5,0
	bgtu	s2,a0,.L1
	mv	a1,s2
	mv	a0,s5
	call	__mulsi3
	mv	s2,a0
	mv	a1,s4
	sub	a0,s1,a0
	call	__udivsi3
	addi	s0,s0,-1
	li	a5,0
	bgtu	s0,a0,.L1
	mv	a1,s0
	mv	a0,s4
	call	__mulsi3
	add	a5,a0,s2
	add	a5,s3,a5
	sltu	a5,a5,s3
	seqz	a5,a5
.L1:
	lw	ra,28(sp)
	lw	s0,24(sp)
	lw	s1,20(sp)
	lw	s2,16(sp)
	lw	s3,12(sp)
	lw	s4,8(sp)
	lw	s5,4(sp)
	mv	a0,a5
	addi	sp,sp,32
	jr	ra
	.size	valid_tensor, .-valid_tensor
	.globl	__muldi3
	.globl	__ashldi3
	.globl	__lshrdi3
	.section	.text.requantize,"ax",@progbits
	.align	2
	.type	requantize, @function
requantize:
	mv	a2,a0
	slli	a0,a1,16
	addi	sp,sp,-48
	srai	a0,a0,16
	sw	s2,32(sp)
	sw	a1,12(sp)
	srli	s2,a1,16
	srai	a3,a2,31
	srai	a1,a0,31
	sw	s0,40(sp)
	sw	s1,36(sp)
	sw	s3,28(sp)
	sw	ra,44(sp)
	call	__muldi3
	srai	a5,a1,31
	xor	s0,a5,a0
	sub	a4,s0,a5
	xor	s1,a5,a1
	sgtu	a3,a4,s0
	sub	s1,s1,a5
	andi	s2,s2,0xff
	mv	s3,a1
	mv	s0,a4
	sub	s1,s1,a3
	beq	s2,zero,.L16
	addi	a2,s2,-1
	li	a0,1
	li	a1,0
	call	__ashldi3
	mv	a5,a0
	add	a0,a0,s0
	sltu	a5,a0,a5
	add	a1,a1,s1
	mv	a2,s2
	add	a1,a5,a1
	call	__lshrdi3
	mv	s0,a0
	mv	s1,a1
.L16:
	bge	s3,zero,.L17
	snez	a5,s0
	neg	s1,s1
	sub	s1,s1,a5
	neg	s0,s0
.L17:
	lb	a5,15(sp)
	srai	a4,a5,31
	add	a0,a5,s0
	sltu	a5,a0,a5
	add	a4,a4,s1
	add	a5,a5,a4
	bgt	a5,zero,.L22
	bne	a5,zero,.L24
	li	a4,127
	bgtu	a0,a4,.L22
.L24:
	li	a4,-1
	blt	a5,a4,.L23
	bne	a5,a4,.L25
	li	a5,-128
	bltu	a0,a5,.L23
.L25:
	slli	a0,a0,24
	srai	a0,a0,24
.L19:
	lw	ra,44(sp)
	lw	s0,40(sp)
	lw	s1,36(sp)
	lw	s2,32(sp)
	lw	s3,28(sp)
	addi	sp,sp,48
	jr	ra
.L22:
	li	a0,127
	j	.L19
.L23:
	li	a0,-128
	j	.L19
	.size	requantize, .-requantize
	.section	.text.valid_i32,"ax",@progbits
	.align	2
	.type	valid_i32, @function
valid_i32:
	addi	sp,sp,-16
	beq	a0,zero,.L32
	li	a4,1073741824
	addi	a1,a1,-1
	addi	a4,a4,-2
	mv	a5,a0
	li	a0,0
	bgtu	a1,a4,.L30
	andi	a5,a5,3
	seqz	a0,a5
.L30:
	addi	sp,sp,16
	jr	ra
.L32:
	li	a0,0
	j	.L30
	.size	valid_i32, .-valid_i32
	.section	.text.fv_nn_tensor_dot_rows,"ax",@progbits
	.align	2
	.globl	fv_nn_tensor_dot_rows
	.type	fv_nn_tensor_dot_rows, @function
fv_nn_tensor_dot_rows:
	addi	sp,sp,-96
	sw	s3,76(sp)
	sw	ra,92(sp)
	sw	s0,88(sp)
	sw	s1,84(sp)
	sw	s2,80(sp)
	sw	s4,72(sp)
	sw	s5,68(sp)
	sw	s6,64(sp)
	sw	s7,60(sp)
	sw	s8,56(sp)
	sw	s9,52(sp)
	sw	s10,48(sp)
	sw	s11,44(sp)
	sw	a2,12(sp)
	li	s3,1
	beq	a0,zero,.L35
	mv	s2,a1
	li	s3,1
	beq	a1,zero,.L35
	mv	s1,a3
	beq	a3,zero,.L35
	or	a3,a1,a3
	or	a3,a3,a0
	andi	a3,a3,3
	mv	s5,a0
	bne	a3,zero,.L35
	mv	s4,a4
	call	valid_tensor
	beq	a0,zero,.L35
	mv	a0,s2
	call	valid_tensor
	beq	a0,zero,.L35
	lw	s7,8(s5)
	lw	a4,8(s2)
	bne	s7,a4,.L35
	lw	a5,12(s5)
	lw	a4,12(s2)
	sw	a5,8(sp)
	bne	a5,a4,.L35
	lw	s0,0(s1)
	beq	s0,zero,.L35
	beq	s4,zero,.L35
	lw	a4,12(s1)
	bne	a4,s4,.L35
	lw	a3,8(s1)
	li	a4,2
	bgtu	a3,a4,.L35
	andi	a4,s0,3
	bne	a4,zero,.L35
	lw	a4,4(s1)
	srli	a4,a4,2
	bgtu	s7,a4,.L35
	slli	a3,s7,2
	addi	a4,a3,-1
	add	a4,s0,a4
	bltu	a4,s0,.L35
	lw	s11,0(s5)
	lw	a4,4(s5)
	li	s3,0
	bltu	s0,s11,.L39
	sub	a1,s0,s11
	sgtu	a4,a4,a1
.L40:
	bne	a4,zero,.L81
	lw	s9,0(s2)
	lw	a4,4(s2)
	bltu	s0,s9,.L41
	sub	a1,s0,s9
	sgtu	a4,a4,a1
.L42:
	bne	a4,zero,.L81
	bgtu	s5,s0,.L43
	sub	a4,s0,s5
	li	a1,31
	bgtu	a4,a1,.L44
.L81:
	li	s3,2
	j	.L35
.L39:
	sub	a4,s11,s0
	sgtu	a4,a3,a4
	j	.L40
.L41:
	sub	a4,s9,s0
	sgtu	a4,a3,a4
	j	.L42
.L43:
	sub	a4,s5,s0
	bgtu	a3,a4,.L81
.L44:
	bgtu	s2,s0,.L45
	sub	a4,s0,s2
	li	a1,31
	bleu	a4,a1,.L81
.L46:
	bgtu	s1,s0,.L47
	sub	s1,s0,s1
	sltiu	s1,s1,16
.L48:
	bne	s1,zero,.L81
	lw	a5,12(sp)
	li	s6,-2147483648
	addi	s6,s6,-1
	srai	a5,a5,31
	sw	a5,20(sp)
	j	.L55
.L45:
	sub	a4,s2,s0
	bleu	a3,a4,.L46
	j	.L81
.L47:
	sub	s1,s1,s0
	sgtu	s1,a3,s1
	j	.L48
.L54:
	lw	a1,16(s5)
	mv	a0,s1
	li	s10,0
	call	__mulsi3
	lw	a1,16(s2)
	mv	s4,a0
	mv	a0,s1
	call	__mulsi3
	lw	a4,12(sp)
	lw	a3,20(sp)
	add	a5,s9,a0
	add	s4,s11,s4
	sw	a5,16(sp)
.L49:
	lw	a5,8(sp)
	bne	a5,s10,.L50
	bgt	a3,zero,.L77
	bne	a3,zero,.L82
	bgtu	a4,s6,.L77
.L82:
	li	a5,-1
	blt	a3,a5,.L78
	bne	a3,a5,.L51
	li	a3,-2147483648
	bltu	a4,a3,.L78
.L51:
	slli	a3,s1,2
	add	a3,s0,a3
	sw	a4,0(a3)
	addi	s1,s1,1
.L55:
	bne	s7,s1,.L54
.L35:
	lw	ra,92(sp)
	lw	s0,88(sp)
	lw	s1,84(sp)
	lw	s2,80(sp)
	lw	s4,72(sp)
	lw	s5,68(sp)
	lw	s6,64(sp)
	lw	s7,60(sp)
	lw	s8,56(sp)
	lw	s9,52(sp)
	lw	s10,48(sp)
	lw	s11,44(sp)
	mv	a0,s3
	lw	s3,76(sp)
	addi	sp,sp,96
	jr	ra
.L50:
	lw	a1,20(s5)
	mv	a0,s10
	sw	a3,28(sp)
	sw	a4,24(sp)
	call	__mulsi3
	add	a0,s4,a0
	lb	s8,0(a0)
	lb	a1,24(s5)
	mv	a0,s10
	addi	s10,s10,1
	sub	s8,s8,a1
	lw	a1,20(s2)
	call	__mulsi3
	lw	a5,16(sp)
	lb	a1,24(s2)
	add	a0,a5,a0
	lb	a0,0(a0)
	sub	a1,a0,a1
	mv	a0,s8
	call	__mulsi3
	lw	a4,24(sp)
	lw	a3,28(sp)
	srai	a1,a0,31
	add	a0,a4,a0
	sltu	t3,a0,a4
	add	a3,a3,a1
	mv	a4,a0
	add	a3,t3,a3
	j	.L49
.L77:
	mv	a4,s6
	j	.L51
.L78:
	li	a4,-2147483648
	j	.L51
	.size	fv_nn_tensor_dot_rows, .-fv_nn_tensor_dot_rows
	.section	.text.fv_nn_dot,"ax",@progbits
	.align	2
	.globl	fv_nn_dot
	.type	fv_nn_dot, @function
fv_nn_dot:
	addi	sp,sp,-64
	sw	ra,60(sp)
	sw	s0,56(sp)
	sw	s1,52(sp)
	sw	s2,48(sp)
	sw	s3,44(sp)
	sw	s4,40(sp)
	sw	s5,36(sp)
	sw	s6,32(sp)
	sw	s7,28(sp)
	sw	s8,24(sp)
	sw	a0,8(sp)
	sw	a1,12(sp)
	sw	a2,0(sp)
	sw	a3,4(sp)
	beq	a0,zero,.L104
	mv	s6,a1
	li	s5,1
	beq	a1,zero,.L87
	mv	s1,a2
	beq	a2,zero,.L87
	beq	a3,zero,.L87
	bne	a3,a1,.L87
	mv	s4,a5
	beq	a5,zero,.L87
	andi	s5,a5,3
	bne	s5,zero,.L104
	mv	s3,a4
	mv	s2,a0
	bltu	a5,a0,.L89
	sub	a2,a5,a0
	sltu	a2,a2,a3
.L90:
	beq	a2,zero,.L114
.L108:
	li	s5,2
	j	.L87
.L89:
	sub	a2,a0,a5
	sltiu	a2,a2,4
	j	.L90
.L114:
	bltu	s4,s1,.L91
	sub	a5,s4,s1
	sgtu	a3,a3,a5
.L92:
	bne	a3,zero,.L108
	li	s8,0
	li	s0,0
	li	s7,0
.L93:
	add	a5,s2,s8
	add	a4,s1,s8
	lb	a1,0(a4)
	lb	a0,0(a5)
	addi	s8,s8,1
	call	__mulsi3
	srai	a4,a0,31
	add	a0,s0,a0
	sltu	a5,a0,s0
	add	s7,s7,a4
	mv	s0,a0
	add	s7,a5,s7
	bne	s6,s8,.L93
	srai	a5,s3,31
	add	s0,s3,a0
	sltu	a4,s0,s3
	add	a5,a5,s7
	add	a4,a4,a5
	bgt	a4,zero,.L105
	bne	a4,zero,.L109
	blt	s0,zero,.L105
.L109:
	li	a5,-1
	blt	a4,a5,.L106
	bne	a4,a5,.L94
	li	a5,-2147483648
	bltu	s0,a5,.L106
.L94:
	sw	s0,0(s4)
.L87:
	lw	ra,60(sp)
	lw	s0,56(sp)
	lw	s1,52(sp)
	lw	s2,48(sp)
	lw	s3,44(sp)
	lw	s4,40(sp)
	lw	s6,32(sp)
	lw	s7,28(sp)
	lw	s8,24(sp)
	mv	a0,s5
	lw	s5,36(sp)
	addi	sp,sp,64
	jr	ra
.L91:
	sub	a3,s1,s4
	sltiu	a3,a3,4
	j	.L92
.L105:
	li	s0,-2147483648
	addi	s0,s0,-1
	j	.L94
.L106:
	li	s0,-2147483648
	j	.L94
.L104:
	li	s5,1
	j	.L87
	.size	fv_nn_dot, .-fv_nn_dot
	.globl	__umodsi3
	.section	.text.fv_nn_dense,"ax",@progbits
	.align	2
	.globl	fv_nn_dense
	.type	fv_nn_dense, @function
fv_nn_dense:
	addi	sp,sp,-96
	sw	ra,92(sp)
	sw	s0,88(sp)
	sw	s1,84(sp)
	sw	s2,80(sp)
	sw	s3,76(sp)
	sw	s4,72(sp)
	sw	s5,68(sp)
	sw	s6,64(sp)
	sw	s7,60(sp)
	sw	s8,56(sp)
	sw	s9,52(sp)
	sw	s10,48(sp)
	sw	s11,44(sp)
	sw	a0,24(sp)
	sw	a1,28(sp)
	sw	a2,16(sp)
	sw	a3,20(sp)
	sw	a6,12(sp)
	beq	a0,zero,.L141
	mv	s6,a1
	li	s0,1
	beq	a1,zero,.L116
	mv	s5,a2
	beq	a2,zero,.L116
	mv	s2,a3
	beq	a3,zero,.L116
	mv	s3,a5
	beq	a5,zero,.L116
	mv	s4,a4
	beq	a4,zero,.L116
	mv	s1,a7
	beq	a7,zero,.L116
	andi	a5,a4,3
	bne	a5,zero,.L116
	lbu	a4,14(sp)
	li	a5,31
	bgtu	a4,a5,.L116
	li	a5,1073741824
	bgeu	s3,a5,.L116
	mv	s7,a0
	mv	a1,s3
	mv	a0,a3
	call	__umodsi3
	mv	s0,a0
	bne	a0,zero,.L141
	mv	a1,s3
	mv	a0,s2
	call	__udivsi3
	bne	a0,s6,.L141
	bltu	s1,s7,.L118
	sub	a5,s1,s7
	sltu	a5,a5,s6
.L119:
	bne	a5,zero,.L147
	bltu	s1,s5,.L120
	sub	a5,s1,s5
	bleu	s2,a5,.L121
.L147:
	li	s0,2
	j	.L116
.L118:
	sub	a5,s7,s1
	sgtu	a5,s3,a5
	j	.L119
.L120:
	sub	a5,s5,s1
	bgtu	s3,a5,.L147
.L121:
	bgtu	s4,s1,.L122
	slli	a5,s3,2
	sub	a4,s1,s4
	sgtu	a5,a5,a4
.L123:
	bne	a5,zero,.L147
	li	s8,-2147483648
	li	s9,0
	li	s10,0
	addi	s8,s8,-1
.L128:
	li	s11,0
	li	s2,0
	li	a2,0
	add	a6,s5,s9
.L124:
	add	a5,a6,s11
	add	a3,s7,s11
	lb	a1,0(a3)
	lb	a0,0(a5)
	sw	a2,8(sp)
	sw	a6,4(sp)
	call	__mulsi3
	lw	a2,8(sp)
	srai	a5,a0,31
	add	a0,s2,a0
	sltu	a3,a0,s2
	add	a5,a2,a5
	addi	s11,s11,1
	lw	a6,4(sp)
	mv	s2,a0
	add	a2,a3,a5
	bgtu	s6,s11,.L124
	slli	a5,s10,2
	add	a5,s4,a5
	lw	a5,0(a5)
	srai	a3,a5,31
	add	s2,a5,a0
	sltu	a5,s2,a5
	add	a3,a3,a2
	add	a5,a5,a3
	bgt	a5,zero,.L144
	bne	a5,zero,.L148
	bgtu	s2,s8,.L144
.L148:
	li	a4,-1
	blt	a5,a4,.L145
	bne	a5,a4,.L149
	li	a5,-2147483648
	bltu	s2,a5,.L145
.L149:
	mv	a0,s2
.L125:
	lw	a1,12(sp)
	add	s9,s9,s6
	call	requantize
	add	a5,s1,s10
	sb	a0,0(a5)
	addi	s10,s10,1
	bgtu	s3,s10,.L128
.L116:
	lw	ra,92(sp)
	mv	a0,s0
	lw	s0,88(sp)
	lw	s1,84(sp)
	lw	s2,80(sp)
	lw	s3,76(sp)
	lw	s4,72(sp)
	lw	s5,68(sp)
	lw	s6,64(sp)
	lw	s7,60(sp)
	lw	s8,56(sp)
	lw	s9,52(sp)
	lw	s10,48(sp)
	lw	s11,44(sp)
	addi	sp,sp,96
	jr	ra
.L122:
	sub	a5,s4,s1
	sgtu	a5,s3,a5
	j	.L123
.L144:
	mv	a0,s8
	j	.L125
.L145:
	li	a0,-2147483648
	j	.L125
.L141:
	li	s0,1
	j	.L116
	.size	fv_nn_dense, .-fv_nn_dense
	.section	.text.fv_nn_requantize,"ax",@progbits
	.align	2
	.globl	fv_nn_requantize
	.type	fv_nn_requantize, @function
fv_nn_requantize:
	addi	sp,sp,-32
	sw	ra,28(sp)
	sw	s0,24(sp)
	sw	a1,12(sp)
	li	a5,1
	beq	a2,zero,.L156
	lbu	a3,14(sp)
	li	a4,31
	li	a5,1
	bgtu	a3,a4,.L156
	mv	s0,a2
	call	requantize
	sb	a0,0(s0)
	li	a5,0
.L156:
	lw	ra,28(sp)
	lw	s0,24(sp)
	mv	a0,a5
	addi	sp,sp,32
	jr	ra
	.size	fv_nn_requantize, .-fv_nn_requantize
	.section	.text.fv_nn_argmax,"ax",@progbits
	.align	2
	.globl	fv_nn_argmax
	.type	fv_nn_argmax, @function
fv_nn_argmax:
	addi	sp,sp,-16
	sw	a0,8(sp)
	sw	a1,12(sp)
	beq	a0,zero,.L171
	mv	a5,a0
	li	a0,1
	beq	a1,zero,.L161
	beq	a2,zero,.L161
	andi	a0,a2,3
	bne	a0,zero,.L171
	bltu	a2,a5,.L163
	sub	a4,a2,a5
	bgtu	a1,a4,.L173
.L177:
	li	a3,0
	li	a4,1
.L165:
	bne	a4,a1,.L167
	sw	a3,0(a2)
.L161:
	addi	sp,sp,16
	jr	ra
.L163:
	sub	a4,a5,a2
	li	a3,3
	bgtu	a4,a3,.L177
.L173:
	li	a0,2
	j	.L161
.L167:
	add	a7,a5,a4
	add	a6,a5,a3
	lb	a7,0(a7)
	lb	a6,0(a6)
	ble	a7,a6,.L166
	mv	a3,a4
.L166:
	addi	a4,a4,1
	j	.L165
.L171:
	li	a0,1
	j	.L161
	.size	fv_nn_argmax, .-fv_nn_argmax
	.section	.text.fv_nn_binary,"ax",@progbits
	.align	2
	.globl	fv_nn_binary
	.type	fv_nn_binary, @function
fv_nn_binary:
	addi	sp,sp,-32
	sw	a0,24(sp)
	sw	a1,28(sp)
	sw	a2,16(sp)
	sw	a3,20(sp)
	sw	a5,8(sp)
	sw	a6,12(sp)
	beq	a0,zero,.L189
	mv	a7,a0
	li	a0,1
	beq	a1,zero,.L178
	beq	a2,zero,.L178
	beq	a3,zero,.L178
	bne	a3,a1,.L178
	beq	a5,zero,.L178
	bne	a6,a3,.L178
	bgtu	a4,a0,.L178
	bgtu	a7,a5,.L180
	sub	t1,a5,a7
	sltu	t1,t1,a6
.L181:
	li	a0,2
	bne	t1,zero,.L178
	bltu	a5,a2,.L182
	sub	a6,a5,a2
	sgtu	a6,a3,a6
.L183:
	li	a0,2
	bne	a6,zero,.L178
	li	a3,0
	li	t4,127
	li	t3,-128
.L187:
	add	a0,a7,a3
	lb	t1,0(a0)
	add	a0,a2,a3
	lb	a6,0(a0)
	sub	a0,t1,a6
	bne	a4,zero,.L185
	add	a0,t1,a6
.L185:
	li	a6,127
	bgt	a0,t4,.L186
	li	a6,-128
	blt	a0,t3,.L186
	slli	a6,a0,24
	srai	a6,a6,24
.L186:
	add	a0,a5,a3
	sb	a6,0(a0)
	addi	a3,a3,1
	bltu	a3,a1,.L187
	li	a0,0
.L178:
	addi	sp,sp,32
	jr	ra
.L180:
	sub	t1,a7,a5
	sgtu	t1,a6,t1
	j	.L181
.L182:
	sub	a3,a2,a5
	sgtu	a6,a6,a3
	j	.L183
.L189:
	li	a0,1
	j	.L178
	.size	fv_nn_binary, .-fv_nn_binary
	.section	.text.fv_nn_clamp,"ax",@progbits
	.align	2
	.globl	fv_nn_clamp
	.type	fv_nn_clamp, @function
fv_nn_clamp:
	addi	sp,sp,-16
	sw	a0,8(sp)
	sw	a1,12(sp)
	sw	a4,0(sp)
	sw	a5,4(sp)
	beq	a0,zero,.L213
	mv	a6,a0
	li	a0,1
	beq	a1,zero,.L206
	bgt	a2,a3,.L206
	beq	a4,zero,.L206
	bne	a5,a1,.L206
	sub	a5,a4,a6
	bleu	a6,a4,.L225
	sub	a5,a6,a4
.L225:
	li	a0,2
	bgtu	a1,a5,.L206
	li	a5,0
	mv	t1,a3
.L212:
	add	a0,a6,a5
	lb	a7,0(a0)
	mv	a0,a2
	bgt	a2,a7,.L210
	mv	a0,t1
	ble	a3,a7,.L211
	mv	a0,a7
.L211:
	slli	a0,a0,24
	srai	a0,a0,24
.L210:
	add	a7,a4,a5
	sb	a0,0(a7)
	addi	a5,a5,1
	bne	a5,a1,.L212
	li	a0,0
.L206:
	addi	sp,sp,16
	jr	ra
.L213:
	li	a0,1
	j	.L206
	.size	fv_nn_clamp, .-fv_nn_clamp
	.section	.text.fv_nn_conv1d,"ax",@progbits
	.align	2
	.globl	fv_nn_conv1d
	.type	fv_nn_conv1d, @function
fv_nn_conv1d:
	addi	sp,sp,-160
	sw	s0,152(sp)
	sw	ra,156(sp)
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
	sw	a0,88(sp)
	sw	a1,92(sp)
	sw	a2,8(sp)
	sw	a3,80(sp)
	sw	a4,84(sp)
	lw	s0,164(sp)
	beq	a0,zero,.L267
	mv	s9,a1
	beq	a1,zero,.L267
	mv	s6,a3
	beq	a3,zero,.L267
	mv	s8,a4
	beq	a4,zero,.L267
	lw	s1,172(sp)
	beq	s1,zero,.L267
	mv	s5,a6
	beq	a6,zero,.L267
	andi	a4,a6,3
	bne	a4,zero,.L267
	mv	s4,a5
	beq	a2,zero,.L267
	beq	s4,zero,.L267
	mv	s2,a7
	beq	a7,zero,.L267
	lw	a5,160(sp)
	beq	a5,zero,.L267
	lbu	a3,170(sp)
	li	a4,31
	bgtu	a3,a4,.L267
	li	s10,1
	bgtu	s0,s10,.L267
	mv	s7,a0
	mv	a1,a2
	mv	a0,s9
	call	__umodsi3
	bne	a0,zero,.L267
	mv	a1,s2
	mv	a0,s8
	call	__umodsi3
	bne	a0,zero,.L267
	li	a4,1073741824
	bgeu	s2,a4,.L267
	mv	a1,s2
	mv	a0,s8
	call	__udivsi3
	lw	a1,8(sp)
	sw	a0,20(sp)
	call	__umodsi3
	mv	s3,a0
	bne	a0,zero,.L267
	lw	a1,8(sp)
	lw	a0,20(sp)
	call	__udivsi3
	bne	a0,s4,.L267
	lw	a1,8(sp)
	mv	a0,s9
	call	__udivsi3
	bne	s0,s10,.L228
	neg	a4,s4
	bgtu	a0,a4,.L277
	addi	s3,s4,-1
.L228:
	add	s11,s3,a0
	li	s0,1
	bltu	s11,s4,.L277
	lw	s10,176(sp)
	mv	a1,s2
	mv	a0,s10
	call	__umodsi3
	mv	s0,a0
	bne	a0,zero,.L267
	lw	a1,160(sp)
	sub	a0,s11,s4
	call	__udivsi3
	addi	a5,a0,1
	mv	a1,s2
	mv	a0,s10
	sw	a5,24(sp)
	call	__udivsi3
	lw	a5,24(sp)
	bne	a0,a5,.L267
	bgtu	s7,s1,.L229
	sub	a4,s1,s7
	sltu	a4,a4,s9
.L230:
	bne	a4,zero,.L274
	bgtu	s6,s1,.L231
	sub	a4,s1,s6
	sgtu	a4,s8,a4
.L232:
	bne	a4,zero,.L274
	bgtu	s5,s1,.L233
	slli	a4,s2,2
	sub	a3,s1,s5
	sgtu	a4,a4,a3
.L234:
	beq	a4,zero,.L280
.L274:
	li	s0,2
	j	.L277
.L229:
	sub	a4,s7,s1
	sgtu	a4,s10,a4
	j	.L230
.L231:
	sub	a4,s6,s1
	sgtu	a4,s10,a4
	j	.L232
.L233:
	sub	a4,s5,s1
	sgtu	a4,s10,a4
	j	.L234
.L242:
	add	a4,s3,s9
	li	s10,0
	bleu	s3,a4,.L235
	mv	s10,s11
.L235:
	lw	a1,8(sp)
	mv	a0,s10
	call	__mulsi3
	lw	a1,8(sp)
	mv	s8,a0
	add	a0,s10,s9
	call	__mulsi3
	lw	a5,16(sp)
	sw	a0,28(sp)
	li	a6,0
	add	a5,s1,a5
	sw	a5,32(sp)
.L241:
	slli	a4,a6,2
	add	a4,s5,a4
	lw	a4,0(a4)
	lw	t5,28(sp)
	mv	t4,s8
	srai	a2,a4,31
	mv	t3,s10
.L236:
	bltu	t3,s4,.L269
	bgt	a2,zero,.L270
	bne	a2,zero,.L275
	li	a5,-2147483648
	addi	a5,a5,-1
	bgtu	a4,a5,.L270
.L275:
	li	a5,-1
	blt	a2,a5,.L271
	bne	a2,a5,.L276
	li	a5,-2147483648
	bltu	a4,a5,.L271
.L276:
	mv	a0,a4
.L238:
	lw	a1,168(sp)
	sw	a6,36(sp)
	call	requantize
	lw	a5,32(sp)
	lw	a6,36(sp)
	add	a4,a5,a6
	lw	a5,20(sp)
	sb	a0,0(a4)
	addi	a6,a6,1
	add	s8,s8,a5
	bgtu	s2,a6,.L241
	lw	a5,12(sp)
	addi	a5,a5,1
	sw	a5,12(sp)
	lw	a5,16(sp)
	add	a5,a5,s2
	sw	a5,16(sp)
	lw	a5,160(sp)
	add	s9,s9,a5
	sub	s11,s11,a5
.L243:
	lw	a5,12(sp)
	lw	a4,24(sp)
	bltu	a5,a4,.L242
.L277:
	lw	ra,156(sp)
	mv	a0,s0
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
.L269:
	li	t1,0
	li	a3,0
	li	a7,0
	add	t0,s7,t5
	add	t6,s6,t4
.L237:
	add	a0,t0,t1
	add	a1,t6,t1
	lb	a1,0(a1)
	lb	a0,0(a0)
	sw	a7,76(sp)
	sw	a3,72(sp)
	sw	a2,68(sp)
	sw	a4,64(sp)
	sw	t5,60(sp)
	sw	t4,56(sp)
	sw	t3,52(sp)
	sw	a6,48(sp)
	sw	t0,44(sp)
	sw	t1,40(sp)
	sw	t6,36(sp)
	call	__mulsi3
	lw	a3,72(sp)
	lw	a7,76(sp)
	lw	t1,40(sp)
	lw	a5,8(sp)
	srai	a1,a0,31
	add	a0,a3,a0
	sltu	t2,a0,a3
	add	a1,a7,a1
	addi	t1,t1,1
	lw	t6,36(sp)
	lw	t0,44(sp)
	lw	a6,48(sp)
	lw	t3,52(sp)
	lw	t4,56(sp)
	lw	t5,60(sp)
	lw	a4,64(sp)
	lw	a2,68(sp)
	mv	a3,a0
	add	a7,t2,a1
	bgtu	a5,t1,.L237
	add	a3,a4,a0
	sltu	a1,a3,a4
	add	a7,a2,a7
	mv	a4,a3
	add	a2,a1,a7
	addi	t3,t3,1
	add	t5,t5,a5
	add	t4,t4,a5
	j	.L236
.L270:
	li	a5,-2147483648
	addi	a0,a5,-1
	j	.L238
.L271:
	li	a0,-2147483648
	j	.L238
.L267:
	li	s0,1
	j	.L277
.L280:
	neg	s9,s3
	mv	s11,s3
	sw	zero,16(sp)
	sw	zero,12(sp)
	j	.L243
	.size	fv_nn_conv1d, .-fv_nn_conv1d
	.globl	__udivdi3
	.globl	__divdi3
	.section	.text.fv_nn_pool,"ax",@progbits
	.align	2
	.globl	fv_nn_pool
	.type	fv_nn_pool, @function
fv_nn_pool:
	addi	sp,sp,-64
	sw	s5,36(sp)
	sw	ra,60(sp)
	sw	s0,56(sp)
	sw	s1,52(sp)
	sw	s2,48(sp)
	sw	s3,44(sp)
	sw	s4,40(sp)
	sw	s6,32(sp)
	sw	s7,28(sp)
	sw	s8,24(sp)
	sw	a0,8(sp)
	sw	a1,12(sp)
	sw	a5,0(sp)
	sw	a6,4(sp)
	li	s5,1
	beq	a0,zero,.L284
	mv	s6,a1
	li	s5,1
	beq	a1,zero,.L284
	mv	s4,a2
	beq	a2,zero,.L284
	mv	s2,a3
	beq	a3,zero,.L284
	bgtu	a2,a1,.L284
	mv	s1,a5
	beq	a5,zero,.L284
	mv	s0,a0
	mv	a1,a3
	sub	a0,s6,a2
	mv	s3,a4
	mv	s7,a6
	call	__udivsi3
	addi	a0,a0,1
	bne	a0,s7,.L284
	bgtu	s3,s5,.L284
	mv	s8,s1
	bltu	s1,s0,.L286
	sub	a5,s1,s0
	li	s5,2
	bleu	s6,a5,.L287
.L284:
	lw	ra,60(sp)
	lw	s0,56(sp)
	lw	s1,52(sp)
	lw	s2,48(sp)
	lw	s3,44(sp)
	lw	s4,40(sp)
	lw	s6,32(sp)
	lw	s7,28(sp)
	lw	s8,24(sp)
	mv	a0,s5
	lw	s5,36(sp)
	addi	sp,sp,64
	jr	ra
.L286:
	sub	a5,s0,s1
	li	s5,2
	bgtu	s7,a5,.L284
.L287:
	srli	s6,s4,1
	add	s1,s1,s7
	j	.L297
.L296:
	lb	a5,0(s0)
	beq	s3,zero,.L308
	li	a4,0
	li	a0,0
	li	s5,0
.L289:
	add	a5,s0,a4
	lb	a5,0(a5)
	addi	a4,a4,1
	srai	a3,a5,31
	add	a5,a0,a5
	sltu	a2,a5,a0
	add	a3,s5,a3
	mv	a0,a5
	add	s5,a2,a3
	bgtu	s4,a4,.L289
	srai	a4,s5,31
	xor	a0,a4,a5
	sub	a1,a0,a4
	xor	a5,a4,s5
	sgtu	a0,a1,a0
	sub	a5,a5,a4
	sub	a5,a5,a0
	add	a0,a1,s6
	sltu	a1,a0,a1
	mv	a2,s4
	li	a3,0
	add	a1,a1,a5
	call	__divdi3
	bge	s5,zero,.L293
	neg	a0,a0
.L293:
	slli	a0,a0,24
	srai	a0,a0,24
	sb	a0,0(s8)
	j	.L292
.L291:
	add	a3,s0,a4
	lbu	a3,0(a3)
	mv	a2,a3
	slli	a3,a3,24
	srai	a3,a3,24
	bge	a3,a5,.L290
	mv	a2,a5
.L290:
	slli	a5,a2,24
	srai	a5,a5,24
	addi	a4,a4,1
.L288:
	bltu	a4,s4,.L291
	sb	a5,0(s8)
.L292:
	addi	s8,s8,1
	add	s0,s0,s2
.L297:
	bne	s8,s1,.L296
	li	s5,0
	j	.L284
.L308:
	li	a4,1
	j	.L288
	.size	fv_nn_pool, .-fv_nn_pool
	.section	.text.fv_nn_stream_init,"ax",@progbits
	.align	2
	.globl	fv_nn_stream_init
	.type	fv_nn_stream_init, @function
fv_nn_stream_init:
	beq	a0,zero,.L317
	addi	sp,sp,-48
	sw	s0,40(sp)
	andi	a5,a0,3
	sw	ra,44(sp)
	sw	s1,36(sp)
	sw	s2,32(sp)
	sw	s3,28(sp)
	mv	s0,a0
	li	a0,1
	bne	a5,zero,.L312
	mv	s1,a1
	beq	a1,zero,.L312
	mv	s2,a2
	beq	a2,zero,.L312
	mv	s3,a3
	beq	a3,zero,.L312
	mv	a1,a3
	mv	a0,a2
	call	__umodsi3
	bne	a0,zero,.L322
	bgtu	s0,s1,.L314
	sub	a5,s1,s0
	li	a4,15
	bleu	a5,a4,.L324
.L330:
	li	a5,0
.L316:
	add	a4,s1,a5
	sb	zero,0(a4)
	addi	a5,a5,1
	bne	s2,a5,.L316
	sw	s1,0(s0)
	sw	s2,4(s0)
	sw	s3,8(s0)
	sw	zero,12(s0)
.L312:
	lw	ra,44(sp)
	lw	s0,40(sp)
	lw	s1,36(sp)
	lw	s2,32(sp)
	lw	s3,28(sp)
	addi	sp,sp,48
	jr	ra
.L314:
	sub	a5,s0,s1
	bleu	s2,a5,.L330
.L324:
	li	a0,2
	j	.L312
.L317:
	li	a0,1
	ret
.L322:
	li	a0,1
	j	.L312
	.size	fv_nn_stream_init, .-fv_nn_stream_init
	.section	.text.fv_nn_stream_push,"ax",@progbits
	.align	2
	.globl	fv_nn_stream_push
	.type	fv_nn_stream_push, @function
fv_nn_stream_push:
	addi	sp,sp,-160
	sw	ra,140(sp)
	sw	s0,136(sp)
	sw	s1,132(sp)
	sw	s2,128(sp)
	sw	s3,124(sp)
	sw	s4,120(sp)
	sw	s5,116(sp)
	sw	s6,112(sp)
	sw	s7,108(sp)
	sw	s8,104(sp)
	sw	s9,100(sp)
	sw	s10,96(sp)
	sw	s11,92(sp)
	sw	a1,72(sp)
	sw	a2,76(sp)
	sw	a3,64(sp)
	sw	a4,68(sp)
	sw	a6,60(sp)
	sw	a7,156(sp)
	beq	a0,zero,.L395
	mv	s1,a5
	andi	a5,a0,3
	mv	s5,a0
	li	s0,1
	bne	a5,zero,.L331
	mv	s10,a1
	beq	a1,zero,.L331
	mv	s8,a2
	beq	a2,zero,.L331
	mv	s2,a3
	beq	a3,zero,.L331
	mv	s9,a4
	beq	a4,zero,.L331
	beq	s1,zero,.L331
	andi	a5,s1,3
	bne	a5,zero,.L331
	mv	s11,a7
	beq	a7,zero,.L331
	lw	s3,160(sp)
	li	a5,1073741824
	addi	a5,a5,-2
	addi	a4,s3,-1
	bgtu	a4,a5,.L331
	lbu	a4,62(sp)
	li	a5,31
	bgtu	a4,a5,.L331
	lw	s7,0(a0)
	beq	s7,zero,.L331
	lw	s4,4(a0)
	beq	s4,zero,.L331
	lw	a5,8(a0)
	sw	a5,12(sp)
	beq	a5,zero,.L331
	bne	a5,a2,.L331
	mv	a1,a2
	mv	a0,s4
	call	__umodsi3
	bne	a0,zero,.L331
	mv	a1,s3
	mv	a0,s9
	call	__umodsi3
	mv	s0,a0
	bne	a0,zero,.L395
	mv	a1,s3
	mv	a0,s9
	call	__udivsi3
	bne	a0,s4,.L395
	mv	a1,s8
	call	__udivsi3
	lw	s6,12(s5)
	sw	a0,16(sp)
	bleu	a0,s6,.L395
	bltu	s10,s7,.L333
	sub	a4,s10,s7
	sgtu	a4,s4,a4
.L334:
	bne	a4,zero,.L411
	bltu	s2,s7,.L335
	sub	a4,s2,s7
	sgtu	a4,s4,a4
.L336:
	bne	a4,zero,.L411
	slli	a3,s3,2
	bltu	s1,s7,.L337
	sub	a4,s1,s7
	sgtu	a4,s4,a4
.L338:
	bne	a4,zero,.L411
	bltu	s5,s7,.L339
	sub	a4,s5,s7
	sgtu	a4,s4,a4
.L340:
	bne	a4,zero,.L411
	bgtu	s5,s10,.L341
	sub	a4,s10,s5
	sltiu	a4,a4,16
.L342:
	bne	a4,zero,.L411
	bgtu	s5,s2,.L343
	sub	a4,s2,s5
	li	a2,15
	bgtu	a4,a2,.L344
.L411:
	li	s0,2
	j	.L331
.L333:
	sub	a4,s7,s10
	sltu	a4,a4,s8
	j	.L334
.L335:
	sub	a4,s7,s2
	sgtu	a4,s9,a4
	j	.L336
.L337:
	sub	a4,s7,s1
	sgtu	a4,a3,a4
	j	.L338
.L339:
	sub	a4,s7,s5
	sltiu	a4,a4,16
	j	.L340
.L341:
	sub	a4,s5,s10
	sltu	a4,a4,s8
	j	.L342
.L343:
	sub	a4,s5,s2
	bgtu	s9,a4,.L411
.L344:
	bgtu	s5,s1,.L345
	sub	a4,s1,s5
	li	a2,15
	bleu	a4,a2,.L411
.L346:
	bltu	s5,s11,.L347
	sub	a4,s5,s11
	sgtu	a4,s3,a4
.L348:
	bne	a4,zero,.L411
	bgtu	s11,s7,.L349
	sub	a4,s7,s11
	sgtu	a4,s3,a4
.L350:
	bne	a4,zero,.L411
	bgtu	s11,s10,.L351
	sub	a4,s10,s11
	sgtu	a4,s3,a4
.L352:
	bne	a4,zero,.L411
	bgtu	s11,s2,.L353
	sub	a4,s2,s11
	sgtu	a4,s3,a4
.L354:
	bne	a4,zero,.L411
	bltu	s1,s11,.L355
	sub	a4,s1,s11
	sgtu	a4,s3,a4
.L356:
	bne	a4,zero,.L411
	lw	a0,12(sp)
	mv	a1,s6
	call	__mulsi3
	li	a4,0
.L357:
	add	a3,s10,a4
	lb	a2,0(a3)
	lw	a5,12(sp)
	add	a3,a0,a4
	add	a3,s7,a3
	sb	a2,0(a3)
	addi	a4,a4,1
	bgtu	a5,a4,.L357
	lw	a5,16(sp)
	addi	s6,s6,1
	bne	s6,a5,.L358
	li	s6,0
.L358:
	li	s8,-2147483648
	addi	a5,s8,-1
	li	s9,0
	li	s10,0
	sw	a5,24(sp)
.L366:
	slli	a4,s10,2
	add	a4,s1,a4
	lw	s8,0(a4)
	srai	a5,s8,31
	sw	a5,20(sp)
	lw	a5,12(sp)
	bltu	s4,a5,.L359
	mv	t6,s9
	li	t5,0
	mv	t3,s6
.L362:
	lw	a0,12(sp)
	mv	a1,t3
	sw	t6,36(sp)
	sw	t5,32(sp)
	sw	t3,28(sp)
	call	__mulsi3
	lw	t6,36(sp)
	lw	t5,32(sp)
	lw	t3,28(sp)
	mv	t0,a0
	li	a2,0
	li	a3,0
	li	t4,0
	add	t2,s2,t6
.L360:
	add	a0,t0,a2
	add	a1,t2,a2
	add	a0,s7,a0
	lb	a1,0(a1)
	lb	a0,0(a0)
	sw	t4,56(sp)
	sw	a3,52(sp)
	sw	t6,48(sp)
	sw	t5,44(sp)
	sw	t3,40(sp)
	sw	t0,36(sp)
	sw	a2,32(sp)
	sw	t2,28(sp)
	call	__mulsi3
	lw	a3,52(sp)
	lw	t4,56(sp)
	lw	a2,32(sp)
	lw	a5,12(sp)
	srai	a1,a0,31
	add	a0,a3,a0
	sltu	ra,a0,a3
	add	a1,t4,a1
	addi	a2,a2,1
	lw	t2,28(sp)
	lw	t0,36(sp)
	lw	t3,40(sp)
	lw	t5,44(sp)
	lw	t6,48(sp)
	mv	a3,a0
	add	t4,ra,a1
	bgtu	a5,a2,.L360
	lw	a5,20(sp)
	add	a3,s8,a0
	sltu	a2,a3,s8
	add	t4,a5,t4
	lw	a5,16(sp)
	add	a2,a2,t4
	sw	a2,20(sp)
	addi	t3,t3,1
	mv	s8,a3
	bne	t3,a5,.L361
	li	t3,0
.L361:
	lw	a5,12(sp)
	addi	t5,t5,1
	add	t6,t6,a5
	lw	a5,16(sp)
	bgtu	a5,t5,.L362
	bgt	a2,zero,.L400
	bne	a2,zero,.L412
	lw	a5,24(sp)
	bgtu	a3,a5,.L400
.L412:
	li	a5,-1
	blt	a2,a5,.L401
	bne	a2,a5,.L359
	li	a2,-2147483648
	bltu	a3,a2,.L401
.L359:
	mv	a0,s8
.L363:
	lw	a1,60(sp)
	add	s9,s9,s4
	call	requantize
	add	a4,s11,s10
	sb	a0,0(a4)
	addi	s10,s10,1
	bgtu	s3,s10,.L366
	sw	s6,12(s5)
.L331:
	lw	ra,140(sp)
	mv	a0,s0
	lw	s0,136(sp)
	lw	s1,132(sp)
	lw	s2,128(sp)
	lw	s3,124(sp)
	lw	s4,120(sp)
	lw	s5,116(sp)
	lw	s6,112(sp)
	lw	s7,108(sp)
	lw	s8,104(sp)
	lw	s9,100(sp)
	lw	s10,96(sp)
	lw	s11,92(sp)
	addi	sp,sp,160
	jr	ra
.L345:
	sub	a4,s5,s1
	bleu	a3,a4,.L346
	j	.L411
.L347:
	sub	a4,s11,s5
	sltiu	a4,a4,16
	j	.L348
.L349:
	sub	a4,s11,s7
	sgtu	a4,s4,a4
	j	.L350
.L351:
	sub	a4,s11,s10
	sltu	a4,a4,s8
	j	.L352
.L353:
	sub	a4,s11,s2
	sgtu	a4,s9,a4
	j	.L354
.L355:
	sub	a4,s11,s1
	sgtu	a4,a3,a4
	j	.L356
.L400:
	lw	a0,24(sp)
	j	.L363
.L401:
	li	a0,-2147483648
	j	.L363
.L395:
	li	s0,1
	j	.L331
	.size	fv_nn_stream_push, .-fv_nn_stream_push
	.section	.text.fv_nn_matmul,"ax",@progbits
	.align	2
	.globl	fv_nn_matmul
	.type	fv_nn_matmul, @function
fv_nn_matmul:
	addi	sp,sp,-128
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
	sw	a6,12(sp)
	sw	a7,124(sp)
	beq	a0,zero,.L454
	mv	s10,a1
	li	s0,1
	beq	a1,zero,.L430
	mv	s5,a3
	beq	a3,zero,.L430
	mv	s6,a4
	beq	a4,zero,.L430
	mv	s3,a2
	beq	a2,zero,.L430
	mv	s4,a5
	beq	a5,zero,.L430
	mv	s1,a7
	beq	a7,zero,.L430
	andi	a5,a5,3
	bne	a5,zero,.L430
	lbu	a4,14(sp)
	li	a5,31
	bgtu	a4,a5,.L430
	mv	s2,a0
	mv	a1,a2
	mv	a0,s10
	call	__umodsi3
	bne	a0,zero,.L430
	mv	a1,s3
	mv	a0,s6
	call	__umodsi3
	bne	a0,zero,.L430
	mv	a1,s3
	mv	a0,s6
	call	__udivsi3
	li	a5,1073741824
	mv	s8,a0
	bgeu	a0,a5,.L430
	lw	s9,128(sp)
	mv	a1,s3
	mv	a0,s10
	call	__udivsi3
	mv	a1,a0
	mv	s7,a0
	mv	a0,s9
	call	__umodsi3
	mv	s0,a0
	bne	a0,zero,.L454
	mv	a1,s7
	mv	a0,s9
	call	__udivsi3
	bne	a0,s8,.L454
	mv	s11,s1
	bltu	s1,s2,.L432
	sub	a5,s1,s2
	sltu	a1,a5,s10
.L433:
	bne	a1,zero,.L458
	bltu	s1,s5,.L434
	sub	a5,s1,s5
	bgeu	a5,s6,.L435
.L458:
	li	s0,2
	j	.L430
.L432:
	sub	a1,s2,s1
	sgtu	a1,s9,a1
	j	.L433
.L434:
	sub	a5,s5,s1
	bgtu	s9,a5,.L458
.L435:
	bgtu	s4,s1,.L436
	slli	a6,s8,2
	sub	a5,s1,s4
	sgtu	s1,a6,a5
.L437:
	beq	s1,zero,.L439
	j	.L458
.L436:
	sub	s1,s4,s1
	sgtu	s1,s9,s1
	j	.L437
.L438:
	lw	a6,12(sp)
	mv	a7,s11
	mv	a0,s2
	mv	a5,s8
	mv	a4,s4
	mv	a2,s5
	mv	a3,s6
	mv	a1,s3
	call	fv_nn_dense
	addi	s1,s1,1
	add	s2,s2,s3
	add	s11,s11,s8
.L439:
	bne	s1,s7,.L438
.L430:
	lw	ra,108(sp)
	mv	a0,s0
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
	addi	sp,sp,128
	jr	ra
.L454:
	li	s0,1
	j	.L430
	.size	fv_nn_matmul, .-fv_nn_matmul
	.section	.text.fv_nn_binary_i32,"ax",@progbits
	.align	2
	.globl	fv_nn_binary_i32
	.type	fv_nn_binary_i32, @function
fv_nn_binary_i32:
	addi	sp,sp,-80
	sw	s0,72(sp)
	sw	s1,68(sp)
	sw	s2,64(sp)
	sw	s3,60(sp)
	sw	s4,56(sp)
	sw	s6,48(sp)
	sw	ra,76(sp)
	sw	s5,52(sp)
	sw	a0,24(sp)
	sw	a1,28(sp)
	sw	a2,16(sp)
	sw	a3,20(sp)
	mv	s2,a4
	sw	a5,8(sp)
	sw	a6,12(sp)
	mv	s1,a0
	mv	s6,a1
	mv	s0,a2
	mv	s3,a5
	mv	s4,a6
	call	valid_i32
	bne	a0,zero,.L464
.L466:
	li	a0,1
.L463:
	lw	ra,76(sp)
	lw	s0,72(sp)
	lw	s1,68(sp)
	lw	s2,64(sp)
	lw	s3,60(sp)
	lw	s4,56(sp)
	lw	s5,52(sp)
	lw	s6,48(sp)
	addi	sp,sp,80
	jr	ra
.L464:
	lw	a1,20(sp)
	mv	a0,s0
	call	valid_i32
	beq	a0,zero,.L466
	lw	s5,20(sp)
	bne	s5,s6,.L466
	mv	a0,s3
	mv	a1,s4
	sw	s3,40(sp)
	sw	s4,44(sp)
	call	valid_i32
	beq	a0,zero,.L466
	bne	s5,s4,.L466
	li	a5,1
	bgtu	s2,a5,.L466
	slli	a5,s5,2
	bltu	s3,s1,.L467
	sub	a4,s3,s1
	sgtu	a4,a5,a4
.L468:
	li	a0,2
	bne	a4,zero,.L463
	sub	a4,s3,s0
	bgeu	s3,s0,.L493
	sub	a4,s0,s3
.L493:
	sgtu	a4,a5,a4
	li	a0,2
	bne	a4,zero,.L463
	li	a0,-2147483648
	li	a2,0
	addi	a0,a0,-1
	li	a6,-1
	j	.L477
.L467:
	sub	a4,s1,s3
	sltu	a4,a4,a5
	j	.L468
.L476:
	add	a4,s1,a2
	add	a3,s0,a2
	lw	a4,0(a4)
	lw	a3,0(a3)
	srai	a1,a4,31
	srai	a7,a3,31
	bne	s2,zero,.L471
	add	a3,a4,a3
	sltu	a4,a3,a4
	add	a1,a1,a7
	add	a1,a4,a1
.L472:
	bgt	a1,zero,.L479
	bne	a1,zero,.L483
	bgtu	a3,a0,.L479
.L483:
	blt	a1,a6,.L480
	bne	a1,a6,.L473
	li	a4,-2147483648
	bltu	a3,a4,.L480
.L473:
	add	a4,s3,a2
	sw	a3,0(a4)
	addi	a2,a2,4
.L477:
	bne	a5,a2,.L476
	li	a0,0
	j	.L463
.L471:
	sub	a3,a4,a3
	sgtu	a4,a3,a4
	sub	a1,a1,a7
	sub	a1,a1,a4
	j	.L472
.L479:
	mv	a3,a0
	j	.L473
.L480:
	li	a3,-2147483648
	j	.L473
	.size	fv_nn_binary_i32, .-fv_nn_binary_i32
	.section	.text.fv_nn_clamp_i32,"ax",@progbits
	.align	2
	.globl	fv_nn_clamp_i32
	.type	fv_nn_clamp_i32, @function
fv_nn_clamp_i32:
	addi	sp,sp,-64
	sw	s0,56(sp)
	sw	s1,52(sp)
	sw	s2,48(sp)
	sw	s3,44(sp)
	sw	s4,40(sp)
	sw	s5,36(sp)
	sw	ra,60(sp)
	sw	a0,8(sp)
	sw	a1,12(sp)
	mv	s3,a2
	mv	s4,a3
	sw	a4,0(sp)
	sw	a5,4(sp)
	mv	s2,a0
	mv	s0,a1
	mv	s1,a4
	mv	s5,a5
	call	valid_i32
	bne	a0,zero,.L495
.L497:
	li	a0,1
.L494:
	lw	ra,60(sp)
	lw	s0,56(sp)
	lw	s1,52(sp)
	lw	s2,48(sp)
	lw	s3,44(sp)
	lw	s4,40(sp)
	lw	s5,36(sp)
	addi	sp,sp,64
	jr	ra
.L495:
	mv	a0,s1
	mv	a1,s5
	sw	s1,24(sp)
	sw	s5,28(sp)
	call	valid_i32
	beq	a0,zero,.L497
	bne	s0,s5,.L497
	bgt	s3,s4,.L497
	slli	a1,s0,2
	sub	a5,s1,s2
	bgeu	s1,s2,.L512
	sub	a5,s2,s1
.L512:
	li	a0,2
	bgtu	a1,a5,.L494
	li	a5,0
.L499:
	bne	a1,a5,.L503
	li	a0,0
	j	.L494
.L503:
	add	a4,s2,a5
	lw	a3,0(a4)
	mv	a4,s3
	bgt	s3,a3,.L501
	mv	a4,s4
	ble	s4,a3,.L501
	mv	a4,a3
.L501:
	add	a3,s1,a5
	sw	a4,0(a3)
	addi	a5,a5,4
	j	.L499
	.size	fv_nn_clamp_i32, .-fv_nn_clamp_i32
	.section	.text.fv_nn_argmax_i32,"ax",@progbits
	.align	2
	.globl	fv_nn_argmax_i32
	.type	fv_nn_argmax_i32, @function
fv_nn_argmax_i32:
	addi	sp,sp,-32
	sw	s0,24(sp)
	sw	ra,28(sp)
	sw	a0,8(sp)
	sw	a1,12(sp)
	mv	s0,a2
	call	valid_i32
	beq	a0,zero,.L522
	li	a0,1
	beq	s0,zero,.L513
	andi	a0,s0,3
	bne	a0,zero,.L522
	lw	a4,8(sp)
	lw	a6,12(sp)
	bltu	s0,a4,.L515
	slli	a5,a6,2
	sub	a3,s0,a4
	bgtu	a5,a3,.L524
.L527:
	li	a3,0
	li	a5,1
.L516:
	bgtu	a6,a5,.L519
	sw	a3,0(s0)
.L513:
	lw	ra,28(sp)
	lw	s0,24(sp)
	addi	sp,sp,32
	jr	ra
.L515:
	sub	a5,a4,s0
	li	a3,3
	bgtu	a5,a3,.L527
.L524:
	li	a0,2
	j	.L513
.L519:
	slli	a1,a5,2
	slli	a2,a3,2
	add	a1,a4,a1
	add	a2,a4,a2
	lw	a1,0(a1)
	lw	a2,0(a2)
	ble	a1,a2,.L518
	mv	a3,a5
.L518:
	addi	a5,a5,1
	j	.L516
.L522:
	li	a0,1
	j	.L513
	.size	fv_nn_argmax_i32, .-fv_nn_argmax_i32
	.ident	"GCC: (13.2.0-11ubuntu1+12) 13.2.0"
