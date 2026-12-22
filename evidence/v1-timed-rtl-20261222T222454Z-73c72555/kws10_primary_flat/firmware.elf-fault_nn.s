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
	.section	.text.valid_i32,"ax",@progbits
	.align	2
	.type	valid_i32, @function
valid_i32:
	addi	sp,sp,-16
	beq	a0,zero,.L17
	li	a4,1073741824
	addi	a1,a1,-1
	addi	a4,a4,-2
	mv	a5,a0
	li	a0,0
	bgtu	a1,a4,.L15
	andi	a5,a5,3
	seqz	a0,a5
.L15:
	addi	sp,sp,16
	jr	ra
.L17:
	li	a0,0
	j	.L15
	.size	valid_i32, .-valid_i32
	.section	.text.products,"ax",@progbits
	.align	2
	.type	products, @function
products:
	addi	sp,sp,-32
	sw	s0,24(sp)
	sw	s1,20(sp)
	sw	s2,16(sp)
	sw	s4,8(sp)
	sw	s5,4(sp)
	sw	ra,28(sp)
	mv	s5,a1
	sw	s3,12(sp)
	mv	s4,a0
	mv	s2,a2
	li	a4,0
	li	s0,0
	li	s1,0
	li	a1,3
.L21:
	sub	a5,s2,a4
	bgtu	a5,a1,.L22
	andi	s3,s2,-4
.L23:
	bltu	s3,s2,.L24
	lw	ra,28(sp)
	mv	a0,s0
	lw	s0,24(sp)
	lw	s2,16(sp)
	lw	s3,12(sp)
	lw	s4,8(sp)
	lw	s5,4(sp)
	mv	a1,s1
	lw	s1,20(sp)
	addi	sp,sp,32
	jr	ra
.L22:
	add	a2,s4,a4
	lbu	a5,1(a2)
	lbu	a3,0(a2)
	add	a0,s5,a4
	slli	a5,a5,8
	or	a5,a5,a3
	lbu	a3,2(a2)
	addi	a4,a4,4
	slli	a3,a3,16
	or	a3,a3,a5
	lbu	a5,3(a2)
	lbu	a2,0(a0)
	slli	a5,a5,24
	or	a5,a5,a3
	lbu	a3,1(a0)
	slli	a3,a3,8
	or	a3,a3,a2
	lbu	a2,2(a0)
	slli	a2,a2,16
	or	a2,a2,a3
	lbu	a3,3(a0)
	slli	a3,a3,24
	or	a3,a3,a2
 #APP
# 28 "fault_v_isa.h" 1
	.insn r 0x0b, 0, 0, a5, a5, a3
# 0 "" 2
 #NO_APP
	srai	a3,a5,31
	add	a5,s0,a5
	sltu	a2,a5,s0
	add	a3,s1,a3
	mv	s0,a5
	add	s1,a2,a3
	j	.L21
.L24:
	add	a5,s4,s3
	add	a4,s5,s3
	lb	a1,0(a4)
	lb	a0,0(a5)
	addi	s3,s3,1
	call	__mulsi3
	add	a5,s0,a0
	srai	a4,a0,31
	sltu	a3,a5,s0
	add	a4,s1,a4
	mv	s0,a5
	add	s1,a3,a4
	j	.L23
	.size	products, .-products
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
	beq	a0,zero,.L26
	mv	s2,a1
	li	s3,1
	beq	a1,zero,.L26
	mv	s1,a3
	beq	a3,zero,.L26
	or	a3,a1,a3
	or	a3,a3,a0
	andi	a3,a3,3
	mv	s5,a0
	bne	a3,zero,.L26
	mv	s4,a4
	call	valid_tensor
	beq	a0,zero,.L26
	mv	a0,s2
	call	valid_tensor
	beq	a0,zero,.L26
	lw	s7,8(s5)
	lw	a4,8(s2)
	bne	s7,a4,.L26
	lw	a5,12(s5)
	lw	a4,12(s2)
	sw	a5,8(sp)
	bne	a5,a4,.L26
	lw	s0,0(s1)
	beq	s0,zero,.L26
	beq	s4,zero,.L26
	lw	a4,12(s1)
	bne	a4,s4,.L26
	lw	a3,8(s1)
	li	a4,2
	bgtu	a3,a4,.L26
	andi	a4,s0,3
	bne	a4,zero,.L26
	lw	a4,4(s1)
	srli	a4,a4,2
	bgtu	s7,a4,.L26
	slli	a3,s7,2
	addi	a4,a3,-1
	add	a4,s0,a4
	bltu	a4,s0,.L26
	lw	s11,0(s5)
	lw	a4,4(s5)
	li	s3,0
	bltu	s0,s11,.L30
	sub	a1,s0,s11
	sgtu	a4,a4,a1
.L31:
	bne	a4,zero,.L72
	lw	s9,0(s2)
	lw	a4,4(s2)
	bltu	s0,s9,.L32
	sub	a1,s0,s9
	sgtu	a4,a4,a1
.L33:
	bne	a4,zero,.L72
	bgtu	s5,s0,.L34
	sub	a4,s0,s5
	li	a1,31
	bgtu	a4,a1,.L35
.L72:
	li	s3,2
	j	.L26
.L30:
	sub	a4,s11,s0
	sgtu	a4,a3,a4
	j	.L31
.L32:
	sub	a4,s9,s0
	sgtu	a4,a3,a4
	j	.L33
.L34:
	sub	a4,s5,s0
	bgtu	a3,a4,.L72
.L35:
	bgtu	s2,s0,.L36
	sub	a4,s0,s2
	li	a1,31
	bleu	a4,a1,.L72
.L37:
	bgtu	s1,s0,.L38
	sub	s1,s0,s1
	sltiu	s1,s1,16
.L39:
	bne	s1,zero,.L72
	lw	a5,12(sp)
	li	s6,-2147483648
	addi	s6,s6,-1
	srai	a5,a5,31
	sw	a5,20(sp)
	j	.L46
.L36:
	sub	a4,s2,s0
	bleu	a3,a4,.L37
	j	.L72
.L38:
	sub	s1,s1,s0
	sgtu	s1,a3,s1
	j	.L39
.L45:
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
.L40:
	lw	a5,8(sp)
	bne	a5,s10,.L41
	bgt	a3,zero,.L68
	bne	a3,zero,.L73
	bgtu	a4,s6,.L68
.L73:
	li	a5,-1
	blt	a3,a5,.L69
	bne	a3,a5,.L42
	li	a3,-2147483648
	bltu	a4,a3,.L69
.L42:
	slli	a3,s1,2
	add	a3,s0,a3
	sw	a4,0(a3)
	addi	s1,s1,1
.L46:
	bne	s7,s1,.L45
.L26:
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
.L41:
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
	j	.L40
.L68:
	mv	a4,s6
	j	.L42
.L69:
	li	a4,-2147483648
	j	.L42
	.size	fv_nn_tensor_dot_rows, .-fv_nn_tensor_dot_rows
	.section	.text.fv_nn_dot,"ax",@progbits
	.align	2
	.globl	fv_nn_dot
	.type	fv_nn_dot, @function
fv_nn_dot:
	addi	sp,sp,-32
	sw	ra,28(sp)
	sw	s0,24(sp)
	sw	s1,20(sp)
	sw	s2,16(sp)
	beq	a0,zero,.L95
	mv	s0,a4
	li	s2,1
	mv	a4,a1
	beq	a1,zero,.L78
	mv	a1,a2
	beq	a2,zero,.L78
	beq	a3,zero,.L78
	bne	a3,a4,.L78
	mv	s1,a5
	beq	a5,zero,.L78
	andi	s2,a5,3
	bne	s2,zero,.L95
	bltu	a5,a0,.L80
	sub	a5,a5,a0
	sltu	a5,a5,a3
.L81:
	bne	a5,zero,.L99
	bltu	s1,a1,.L82
	sub	a5,s1,a1
	sgtu	a3,a3,a5
.L83:
	beq	a3,zero,.L104
.L99:
	li	s2,2
	j	.L78
.L80:
	sub	a5,a0,a5
	sltiu	a5,a5,4
	j	.L81
.L82:
	sub	a3,a1,s1
	sltiu	a3,a3,4
	j	.L83
.L104:
	mv	a2,a4
	call	products
	srai	a5,s0,31
	add	a0,s0,a0
	sltu	s0,a0,s0
	add	a5,a5,a1
	add	a1,s0,a5
	bgt	a1,zero,.L96
	bne	a1,zero,.L100
	blt	a0,zero,.L96
.L100:
	li	a5,-1
	blt	a1,a5,.L97
	bne	a1,a5,.L84
	li	a5,-2147483648
	bltu	a0,a5,.L97
.L84:
	sw	a0,0(s1)
.L78:
	lw	ra,28(sp)
	lw	s0,24(sp)
	lw	s1,20(sp)
	mv	a0,s2
	lw	s2,16(sp)
	addi	sp,sp,32
	jr	ra
.L96:
	li	a0,-2147483648
	addi	a0,a0,-1
	j	.L84
.L97:
	li	a0,-2147483648
	j	.L84
.L95:
	li	s2,1
	j	.L78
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
	sw	a6,12(sp)
	beq	a0,zero,.L132
	mv	s3,a1
	li	s0,1
	beq	a1,zero,.L107
	mv	s2,a2
	beq	a2,zero,.L107
	mv	s8,a3
	beq	a3,zero,.L107
	mv	s5,a5
	beq	a5,zero,.L107
	mv	s6,a4
	beq	a4,zero,.L107
	mv	s1,a7
	beq	a7,zero,.L107
	andi	a5,a4,3
	bne	a5,zero,.L107
	lbu	s7,14(sp)
	li	a5,31
	bgtu	s7,a5,.L107
	li	a5,1073741824
	bgeu	s5,a5,.L107
	mv	s4,a0
	mv	a1,s5
	mv	a0,a3
	call	__umodsi3
	mv	s0,a0
	bne	a0,zero,.L132
	mv	a1,s5
	mv	a0,s8
	call	__udivsi3
	bne	a0,s3,.L132
	bltu	s1,s4,.L109
	sub	a5,s1,s4
	sltu	a5,a5,s3
.L110:
	bne	a5,zero,.L138
	mv	s9,s2
	bltu	s1,s2,.L111
	sub	s2,s1,s2
	bleu	s8,s2,.L112
.L138:
	li	s0,2
	j	.L107
.L109:
	sub	a5,s4,s1
	sgtu	a5,s5,a5
	j	.L110
.L111:
	sub	s2,s2,s1
	bgtu	s5,s2,.L138
.L112:
	bgtu	s6,s1,.L113
	slli	a5,s5,2
	sub	a4,s1,s6
	sgtu	a5,a5,a4
.L114:
	bne	a5,zero,.L138
	lhu	a5,12(sp)
	slli	s7,s7,16
	li	s8,-2147483648
	or	s7,a5,s7
	lbu	a5,15(sp)
	li	s2,0
	addi	s10,s8,-1
	slli	a5,a5,21
	or	s7,s7,a5
	li	s11,-1
.L118:
	mv	a2,s3
	mv	a1,s9
	mv	a0,s4
	call	products
	slli	a5,s2,2
	add	a5,s6,a5
	lw	a5,0(a5)
	srai	a4,a5,31
	add	a3,a5,a0
	sltu	a5,a3,a5
	add	a4,a4,a1
	add	a1,a5,a4
	bgt	a1,zero,.L135
	bne	a1,zero,.L139
	bgtu	a3,s10,.L135
.L139:
	blt	a1,s11,.L136
	bne	a1,s11,.L115
	bltu	a3,s8,.L136
.L115:
	add	a5,s1,s2
 #APP
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a3, a3, s7
# 0 "" 2
 #NO_APP
	addi	s2,s2,1
	sb	a3,0(a5)
	add	s9,s9,s3
	bgtu	s5,s2,.L118
.L107:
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
.L113:
	sub	a5,s6,s1
	sgtu	a5,s5,a5
	j	.L114
.L135:
	mv	a3,s10
	j	.L115
.L136:
	li	a3,-2147483648
	j	.L115
.L132:
	li	s0,1
	j	.L107
	.size	fv_nn_dense, .-fv_nn_dense
	.section	.text.fv_nn_requantize,"ax",@progbits
	.align	2
	.globl	fv_nn_requantize
	.type	fv_nn_requantize, @function
fv_nn_requantize:
	addi	sp,sp,-16
	sw	a1,12(sp)
	beq	a2,zero,.L149
	lbu	a3,14(sp)
	li	a4,31
	mv	a5,a0
	li	a0,1
	bgtu	a3,a4,.L147
	lhu	a4,12(sp)
	slli	a3,a3,16
	li	a0,0
	or	a4,a4,a3
	lbu	a3,15(sp)
	slli	a3,a3,21
	or	a4,a4,a3
 #APP
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a5, a5, a4
# 0 "" 2
 #NO_APP
	sb	a5,0(a2)
.L147:
	addi	sp,sp,16
	jr	ra
.L149:
	li	a0,1
	j	.L147
	.size	fv_nn_requantize, .-fv_nn_requantize
	.section	.text.fv_nn_argmax,"ax",@progbits
	.align	2
	.globl	fv_nn_argmax
	.type	fv_nn_argmax, @function
fv_nn_argmax:
	addi	sp,sp,-16
	sw	a0,8(sp)
	sw	a1,12(sp)
	beq	a0,zero,.L162
	mv	a5,a0
	li	a0,1
	beq	a1,zero,.L152
	beq	a2,zero,.L152
	andi	a0,a2,3
	bne	a0,zero,.L162
	bltu	a2,a5,.L154
	sub	a4,a2,a5
	bgtu	a1,a4,.L164
.L168:
	li	a3,0
	li	a4,1
.L156:
	bne	a4,a1,.L158
	sw	a3,0(a2)
.L152:
	addi	sp,sp,16
	jr	ra
.L154:
	sub	a4,a5,a2
	li	a3,3
	bgtu	a4,a3,.L168
.L164:
	li	a0,2
	j	.L152
.L158:
	add	a7,a5,a4
	add	a6,a5,a3
	lb	a7,0(a7)
	lb	a6,0(a6)
	ble	a7,a6,.L157
	mv	a3,a4
.L157:
	addi	a4,a4,1
	j	.L156
.L162:
	li	a0,1
	j	.L152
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
	beq	a0,zero,.L180
	mv	a7,a0
	li	a0,1
	beq	a1,zero,.L169
	beq	a2,zero,.L169
	beq	a3,zero,.L169
	bne	a3,a1,.L169
	beq	a5,zero,.L169
	bne	a6,a3,.L169
	bgtu	a4,a0,.L169
	bgtu	a7,a5,.L171
	sub	t1,a5,a7
	sltu	t1,t1,a6
.L172:
	li	a0,2
	bne	t1,zero,.L169
	bltu	a5,a2,.L173
	sub	a6,a5,a2
	sgtu	a6,a3,a6
.L174:
	li	a0,2
	bne	a6,zero,.L169
	li	a3,0
	li	t4,127
	li	t3,-128
.L178:
	add	a0,a7,a3
	lb	t1,0(a0)
	add	a0,a2,a3
	lb	a6,0(a0)
	sub	a0,t1,a6
	bne	a4,zero,.L176
	add	a0,t1,a6
.L176:
	li	a6,127
	bgt	a0,t4,.L177
	li	a6,-128
	blt	a0,t3,.L177
	slli	a6,a0,24
	srai	a6,a6,24
.L177:
	add	a0,a5,a3
	sb	a6,0(a0)
	addi	a3,a3,1
	bltu	a3,a1,.L178
	li	a0,0
.L169:
	addi	sp,sp,32
	jr	ra
.L171:
	sub	t1,a7,a5
	sgtu	t1,a6,t1
	j	.L172
.L173:
	sub	a3,a2,a5
	sgtu	a6,a6,a3
	j	.L174
.L180:
	li	a0,1
	j	.L169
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
	beq	a0,zero,.L204
	mv	a6,a0
	li	a0,1
	beq	a1,zero,.L197
	bgt	a2,a3,.L197
	beq	a4,zero,.L197
	bne	a5,a1,.L197
	sub	a5,a4,a6
	bleu	a6,a4,.L216
	sub	a5,a6,a4
.L216:
	li	a0,2
	bgtu	a1,a5,.L197
	li	a5,0
	mv	t1,a3
.L203:
	add	a0,a6,a5
	lb	a7,0(a0)
	mv	a0,a2
	bgt	a2,a7,.L201
	mv	a0,t1
	ble	a3,a7,.L202
	mv	a0,a7
.L202:
	slli	a0,a0,24
	srai	a0,a0,24
.L201:
	add	a7,a4,a5
	sb	a0,0(a7)
	addi	a5,a5,1
	bne	a5,a1,.L203
	li	a0,0
.L197:
	addi	sp,sp,16
	jr	ra
.L204:
	li	a0,1
	j	.L197
	.size	fv_nn_clamp, .-fv_nn_clamp
	.section	.text.fv_nn_conv1d,"ax",@progbits
	.align	2
	.globl	fv_nn_conv1d
	.type	fv_nn_conv1d, @function
fv_nn_conv1d:
	addi	sp,sp,-144
	sw	s0,136(sp)
	sw	ra,140(sp)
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
	sw	a2,4(sp)
	lw	s0,148(sp)
	beq	a0,zero,.L258
	mv	s9,a1
	beq	a1,zero,.L258
	mv	s6,a3
	beq	a3,zero,.L258
	mv	s8,a4
	beq	a4,zero,.L258
	lw	s1,156(sp)
	beq	s1,zero,.L258
	mv	s5,a6
	beq	a6,zero,.L258
	andi	a4,a6,3
	bne	a4,zero,.L258
	mv	s4,a5
	beq	a2,zero,.L258
	beq	s4,zero,.L258
	mv	s2,a7
	beq	a7,zero,.L258
	lw	a5,144(sp)
	beq	a5,zero,.L258
	lbu	s11,154(sp)
	li	a4,31
	bgtu	s11,a4,.L258
	li	s10,1
	bgtu	s0,s10,.L258
	mv	s7,a0
	mv	a1,a2
	mv	a0,s9
	call	__umodsi3
	bne	a0,zero,.L258
	mv	a1,s2
	mv	a0,s8
	call	__umodsi3
	bne	a0,zero,.L258
	li	a4,1073741824
	bgeu	s2,a4,.L258
	mv	a1,s2
	mv	a0,s8
	call	__udivsi3
	lw	a1,4(sp)
	sw	a0,8(sp)
	call	__umodsi3
	mv	s3,a0
	bne	a0,zero,.L258
	lw	a1,4(sp)
	lw	a0,8(sp)
	call	__udivsi3
	bne	a0,s4,.L258
	lw	a1,4(sp)
	mv	a0,s9
	call	__udivsi3
	bne	s0,s10,.L219
	neg	a4,s4
	bltu	a4,a0,.L267
	addi	s3,s4,-1
.L219:
	add	a4,a0,s3
	sw	a4,12(sp)
	li	s0,1
	bltu	a4,s4,.L267
	lw	s10,160(sp)
	mv	a1,s2
	mv	a0,s10
	call	__umodsi3
	mv	s0,a0
	bne	a0,zero,.L258
	lw	a4,12(sp)
	lw	a1,144(sp)
	sub	a0,a4,s4
	call	__udivsi3
	addi	a5,a0,1
	mv	a1,s2
	mv	a0,s10
	sw	a5,12(sp)
	call	__udivsi3
	lw	a5,12(sp)
	bne	a0,a5,.L258
	bltu	s1,s7,.L220
	sub	a4,s1,s7
	sltu	a4,a4,s9
.L221:
	bne	a4,zero,.L264
	bgtu	s6,s1,.L222
	sub	a4,s1,s6
	sgtu	a4,s8,a4
.L223:
	bne	a4,zero,.L264
	bgtu	s5,s1,.L224
	slli	a4,s2,2
	sub	a3,s1,s5
	sgtu	a4,a4,a3
.L225:
	beq	a4,zero,.L269
.L264:
	li	s0,2
	j	.L267
.L220:
	sub	a4,s7,s1
	sgtu	a4,s10,a4
	j	.L221
.L222:
	sub	a4,s6,s1
	sgtu	a4,s10,a4
	j	.L223
.L224:
	sub	a4,s5,s1
	sgtu	a4,s10,a4
	j	.L225
.L233:
	add	a4,s3,a7
	li	s8,0
	bleu	s3,a4,.L226
	mv	s8,s11
.L226:
	lw	a1,4(sp)
	add	a0,s8,a7
	sw	a7,32(sp)
	call	__mulsi3
	lw	a1,4(sp)
	add	a5,s7,a0
	mv	a0,s8
	sw	a5,16(sp)
	call	__mulsi3
	add	a5,s6,a0
	lw	a7,32(sp)
	sw	a5,24(sp)
	add	a5,s1,s10
	li	t5,0
	li	a6,0
	sw	a5,28(sp)
.L232:
	slli	a4,a6,2
	add	a4,s5,a4
	lw	a4,0(a4)
	lw	a5,24(sp)
	lw	t0,16(sp)
	srai	a3,a4,31
	add	t2,t5,a5
	mv	t6,s8
.L227:
	bltu	t6,s4,.L228
	bgt	a3,zero,.L260
	bne	a3,zero,.L265
	li	a5,-2147483648
	addi	a5,a5,-1
	bgtu	a4,a5,.L260
.L265:
	li	a5,-1
	blt	a3,a5,.L261
	bne	a3,a5,.L229
	li	a5,-2147483648
	bltu	a4,a5,.L261
.L229:
	lw	a5,20(sp)
 #APP
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, a4, a4, a5
# 0 "" 2
 #NO_APP
	lw	a5,28(sp)
	add	a3,a5,a6
	lw	a5,8(sp)
	sb	a4,0(a3)
	addi	a6,a6,1
	add	t5,t5,a5
	bgtu	s2,a6,.L232
	lw	a5,144(sp)
	addi	s9,s9,1
	add	s10,s10,s2
	add	a7,a7,a5
	sub	s11,s11,a5
.L234:
	lw	a5,12(sp)
	bltu	s9,a5,.L233
.L267:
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
	addi	sp,sp,144
	jr	ra
.L228:
	lw	a2,4(sp)
	mv	a1,t2
	mv	a0,t0
	sw	a3,60(sp)
	sw	a4,56(sp)
	sw	a7,52(sp)
	sw	t5,48(sp)
	sw	t6,44(sp)
	sw	a6,40(sp)
	sw	t2,36(sp)
	sw	t0,32(sp)
	call	products
	lw	a4,56(sp)
	lw	a3,60(sp)
	lw	a5,4(sp)
	lw	t6,44(sp)
	lw	t0,32(sp)
	lw	t2,36(sp)
	add	a0,a4,a0
	sltu	a2,a0,a4
	add	a1,a3,a1
	lw	a7,52(sp)
	lw	t5,48(sp)
	lw	a6,40(sp)
	mv	a4,a0
	add	a3,a2,a1
	addi	t6,t6,1
	add	t0,t0,a5
	add	t2,t2,a5
	j	.L227
.L260:
	li	a5,-2147483648
	addi	a4,a5,-1
	j	.L229
.L261:
	li	a4,-2147483648
	j	.L229
.L258:
	li	s0,1
	j	.L267
.L269:
	lhu	a4,152(sp)
	slli	s11,s11,16
	neg	a7,s3
	or	s11,a4,s11
	lbu	a4,155(sp)
	li	s10,0
	li	s9,0
	slli	a4,a4,21
	or	a5,s11,a4
	sw	a5,20(sp)
	mv	s11,s3
	j	.L234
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
	beq	a0,zero,.L273
	mv	s6,a1
	li	s5,1
	beq	a1,zero,.L273
	mv	s4,a2
	beq	a2,zero,.L273
	mv	s2,a3
	beq	a3,zero,.L273
	bgtu	a2,a1,.L273
	mv	s1,a5
	beq	a5,zero,.L273
	mv	s0,a0
	mv	a1,a3
	sub	a0,s6,a2
	mv	s3,a4
	mv	s7,a6
	call	__udivsi3
	addi	a0,a0,1
	bne	a0,s7,.L273
	bgtu	s3,s5,.L273
	mv	s8,s1
	bltu	s1,s0,.L275
	sub	a5,s1,s0
	li	s5,2
	bleu	s6,a5,.L276
.L273:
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
.L275:
	sub	a5,s0,s1
	li	s5,2
	bgtu	s7,a5,.L273
.L276:
	srli	s6,s4,1
	add	s1,s1,s7
	j	.L286
.L285:
	lb	a5,0(s0)
	beq	s3,zero,.L297
	li	a4,0
	li	a0,0
	li	s5,0
.L278:
	add	a5,s0,a4
	lb	a5,0(a5)
	addi	a4,a4,1
	srai	a3,a5,31
	add	a5,a0,a5
	sltu	a2,a5,a0
	add	a3,s5,a3
	mv	a0,a5
	add	s5,a2,a3
	bgtu	s4,a4,.L278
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
	bge	s5,zero,.L282
	neg	a0,a0
.L282:
	slli	a0,a0,24
	srai	a0,a0,24
	sb	a0,0(s8)
	j	.L281
.L280:
	add	a3,s0,a4
	lbu	a3,0(a3)
	mv	a2,a3
	slli	a3,a3,24
	srai	a3,a3,24
	bge	a3,a5,.L279
	mv	a2,a5
.L279:
	slli	a5,a2,24
	srai	a5,a5,24
	addi	a4,a4,1
.L277:
	bltu	a4,s4,.L280
	sb	a5,0(s8)
.L281:
	addi	s8,s8,1
	add	s0,s0,s2
.L286:
	bne	s8,s1,.L285
	li	s5,0
	j	.L273
.L297:
	li	a4,1
	j	.L277
	.size	fv_nn_pool, .-fv_nn_pool
	.section	.text.fv_nn_stream_init,"ax",@progbits
	.align	2
	.globl	fv_nn_stream_init
	.type	fv_nn_stream_init, @function
fv_nn_stream_init:
	beq	a0,zero,.L306
	addi	sp,sp,-48
	sw	s0,40(sp)
	andi	a5,a0,3
	sw	ra,44(sp)
	sw	s1,36(sp)
	sw	s2,32(sp)
	sw	s3,28(sp)
	mv	s0,a0
	li	a0,1
	bne	a5,zero,.L301
	mv	s1,a1
	beq	a1,zero,.L301
	mv	s2,a2
	beq	a2,zero,.L301
	mv	s3,a3
	beq	a3,zero,.L301
	mv	a1,a3
	mv	a0,a2
	call	__umodsi3
	bne	a0,zero,.L311
	bgtu	s0,s1,.L303
	sub	a5,s1,s0
	li	a4,15
	bleu	a5,a4,.L313
.L319:
	li	a5,0
.L305:
	add	a4,s1,a5
	sb	zero,0(a4)
	addi	a5,a5,1
	bne	s2,a5,.L305
	sw	s1,0(s0)
	sw	s2,4(s0)
	sw	s3,8(s0)
	sw	zero,12(s0)
.L301:
	lw	ra,44(sp)
	lw	s0,40(sp)
	lw	s1,36(sp)
	lw	s2,32(sp)
	lw	s3,28(sp)
	addi	sp,sp,48
	jr	ra
.L303:
	sub	a5,s0,s1
	bleu	s2,a5,.L319
.L313:
	li	a0,2
	j	.L301
.L306:
	li	a0,1
	ret
.L311:
	li	a0,1
	j	.L301
	.size	fv_nn_stream_init, .-fv_nn_stream_init
	.section	.text.fv_nn_stream_push,"ax",@progbits
	.align	2
	.globl	fv_nn_stream_push
	.type	fv_nn_stream_push, @function
fv_nn_stream_push:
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
	sw	a1,40(sp)
	sw	a2,44(sp)
	sw	a3,32(sp)
	sw	a4,36(sp)
	sw	a6,28(sp)
	sw	a7,124(sp)
	beq	a0,zero,.L383
	mv	s4,a5
	andi	a5,a0,3
	mv	s1,a0
	li	s0,1
	bne	a5,zero,.L320
	mv	s11,a1
	beq	a1,zero,.L320
	mv	s8,a2
	beq	a2,zero,.L320
	mv	s5,a3
	beq	a3,zero,.L320
	mv	s10,a4
	beq	a4,zero,.L320
	beq	s4,zero,.L320
	andi	a4,s4,3
	bne	a4,zero,.L320
	mv	s2,a7
	beq	a7,zero,.L320
	lw	s6,128(sp)
	li	a4,1073741824
	addi	a4,a4,-2
	addi	a3,s6,-1
	bgtu	a3,a4,.L320
	lbu	a5,30(sp)
	li	a4,31
	sw	a5,0(sp)
	bgtu	a5,a4,.L320
	lw	s3,0(a0)
	beq	s3,zero,.L320
	lw	s7,4(a0)
	beq	s7,zero,.L320
	lw	s9,8(a0)
	beq	s9,zero,.L320
	bne	s9,a2,.L320
	mv	a1,a2
	mv	a0,s7
	call	__umodsi3
	bne	a0,zero,.L320
	mv	a1,s6
	mv	a0,s10
	call	__umodsi3
	mv	s0,a0
	bne	a0,zero,.L383
	mv	a1,s6
	mv	a0,s10
	call	__udivsi3
	bne	a0,s7,.L383
	mv	a1,s8
	call	__udivsi3
	lw	a1,12(s1)
	mv	a3,a0
	bleu	a0,a1,.L383
	bltu	s11,s3,.L322
	sub	a4,s11,s3
	sgtu	a4,s7,a4
.L323:
	bne	a4,zero,.L399
	bltu	s5,s3,.L324
	sub	a4,s5,s3
	sgtu	a4,s7,a4
.L325:
	bne	a4,zero,.L399
	slli	a2,s6,2
	bltu	s4,s3,.L326
	sub	a4,s4,s3
	sgtu	a4,s7,a4
.L327:
	bne	a4,zero,.L399
	bltu	s1,s3,.L328
	sub	a4,s1,s3
	sgtu	a4,s7,a4
.L329:
	bne	a4,zero,.L399
	bgtu	s1,s11,.L330
	sub	a4,s11,s1
	sltiu	a4,a4,16
.L331:
	bne	a4,zero,.L399
	bgtu	s1,s5,.L332
	sub	a4,s5,s1
	li	a0,15
	bgtu	a4,a0,.L333
.L399:
	li	s0,2
	j	.L320
.L322:
	sub	a4,s3,s11
	sltu	a4,a4,s8
	j	.L323
.L324:
	sub	a4,s3,s5
	sgtu	a4,s10,a4
	j	.L325
.L326:
	sub	a4,s3,s4
	sgtu	a4,a2,a4
	j	.L327
.L328:
	sub	a4,s3,s1
	sltiu	a4,a4,16
	j	.L329
.L330:
	sub	a4,s1,s11
	sltu	a4,a4,s8
	j	.L331
.L332:
	sub	a4,s1,s5
	bgtu	s10,a4,.L399
.L333:
	bgtu	s1,s4,.L334
	sub	a4,s4,s1
	li	a0,15
	bleu	a4,a0,.L399
.L335:
	bltu	s1,s2,.L336
	sub	a4,s1,s2
	sgtu	a4,s6,a4
.L337:
	bne	a4,zero,.L399
	bgtu	s2,s3,.L338
	sub	a4,s3,s2
	sgtu	a4,s6,a4
.L339:
	bne	a4,zero,.L399
	bgtu	s2,s11,.L340
	sub	a4,s11,s2
	sgtu	a4,s6,a4
.L341:
	bne	a4,zero,.L399
	bgtu	s2,s5,.L342
	sub	a4,s5,s2
	sgtu	a4,s6,a4
.L343:
	bne	a4,zero,.L399
	bltu	s4,s2,.L344
	sub	a4,s4,s2
	sgtu	a4,s6,a4
.L345:
	bne	a4,zero,.L399
	mv	a0,s9
	sw	a3,8(sp)
	sw	a1,4(sp)
	call	__mulsi3
	lw	a3,8(sp)
	lw	a1,4(sp)
	li	a4,0
.L346:
	add	a2,s11,a4
	lb	a6,0(a2)
	add	a2,a0,a4
	add	a2,s3,a2
	sb	a6,0(a2)
	addi	a4,a4,1
	bgtu	s9,a4,.L346
	addi	a7,a1,1
	bne	a7,a3,.L347
	li	a7,0
.L347:
	lw	a5,0(sp)
	lhu	a4,28(sp)
	li	t3,0
	slli	s11,a5,16
	lbu	a5,31(sp)
	or	a4,a4,s11
	li	s11,0
	slli	a5,a5,21
	or	a4,a4,a5
.L354:
	slli	a5,s11,2
	add	a5,s4,a5
	lw	s8,0(a5)
	srai	t6,s8,31
	bltu	s7,s9,.L351
	add	s10,s5,t3
	li	t5,0
	mv	a6,a7
.L350:
	mv	a1,a6
	mv	a0,s9
	sw	t6,24(sp)
	sw	t3,20(sp)
	sw	a4,16(sp)
	sw	t5,12(sp)
	sw	a3,8(sp)
	sw	a7,4(sp)
	sw	a6,0(sp)
	call	__mulsi3
	mv	a2,s9
	mv	a1,s10
	add	a0,s3,a0
	call	products
	lw	t6,24(sp)
	lw	a6,0(sp)
	add	a0,s8,a0
	lw	a3,8(sp)
	sltu	a5,a0,s8
	add	a1,t6,a1
	add	a5,a5,a1
	li	a2,-2147483648
	addi	a6,a6,1
	lw	a7,4(sp)
	lw	t5,12(sp)
	lw	a4,16(sp)
	lw	t3,20(sp)
	mv	s8,a0
	mv	t6,a5
	addi	t1,a2,-1
	li	t4,-1
	bne	a6,a3,.L349
	li	a6,0
.L349:
	addi	t5,t5,1
	add	s10,s10,s9
	bgtu	a3,t5,.L350
	bgt	a5,zero,.L388
	bne	a5,zero,.L400
	bgtu	a0,t1,.L388
.L400:
	blt	a5,t4,.L389
	bne	a5,t4,.L351
	li	a5,-2147483648
	bltu	a0,a5,.L389
.L351:
	add	a5,s2,s11
 #APP
# 36 "fault_v_isa.h" 1
	.insn r 0x0b, 4, 1, s8, s8, a4
# 0 "" 2
 #NO_APP
	addi	s11,s11,1
	sb	s8,0(a5)
	add	t3,t3,s7
	bgtu	s6,s11,.L354
	sw	a7,12(s1)
.L320:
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
.L334:
	sub	a4,s1,s4
	bleu	a2,a4,.L335
	j	.L399
.L336:
	sub	a4,s2,s1
	sltiu	a4,a4,16
	j	.L337
.L338:
	sub	a4,s2,s3
	sgtu	a4,s7,a4
	j	.L339
.L340:
	sub	a4,s2,s11
	sltu	a4,a4,s8
	j	.L341
.L342:
	sub	a4,s2,s5
	sgtu	a4,s10,a4
	j	.L343
.L344:
	sub	a4,s2,s4
	sgtu	a4,a2,a4
	j	.L345
.L388:
	mv	s8,t1
	j	.L351
.L389:
	li	s8,-2147483648
	j	.L351
.L383:
	li	s0,1
	j	.L320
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
	beq	a0,zero,.L441
	mv	s10,a1
	li	s0,1
	beq	a1,zero,.L417
	mv	s5,a3
	beq	a3,zero,.L417
	mv	s6,a4
	beq	a4,zero,.L417
	mv	s3,a2
	beq	a2,zero,.L417
	mv	s4,a5
	beq	a5,zero,.L417
	mv	s1,a7
	beq	a7,zero,.L417
	andi	a5,a5,3
	bne	a5,zero,.L417
	lbu	a4,14(sp)
	li	a5,31
	bgtu	a4,a5,.L417
	mv	s2,a0
	mv	a1,a2
	mv	a0,s10
	call	__umodsi3
	bne	a0,zero,.L417
	mv	a1,s3
	mv	a0,s6
	call	__umodsi3
	bne	a0,zero,.L417
	mv	a1,s3
	mv	a0,s6
	call	__udivsi3
	li	a5,1073741824
	mv	s8,a0
	bgeu	a0,a5,.L417
	lw	s9,128(sp)
	mv	a1,s3
	mv	a0,s10
	call	__udivsi3
	mv	a1,a0
	mv	s7,a0
	mv	a0,s9
	call	__umodsi3
	mv	s0,a0
	bne	a0,zero,.L441
	mv	a1,s7
	mv	a0,s9
	call	__udivsi3
	bne	a0,s8,.L441
	mv	s11,s1
	bltu	s1,s2,.L419
	sub	a5,s1,s2
	sltu	a1,a5,s10
.L420:
	bne	a1,zero,.L445
	bltu	s1,s5,.L421
	sub	a5,s1,s5
	bgeu	a5,s6,.L422
.L445:
	li	s0,2
	j	.L417
.L419:
	sub	a1,s2,s1
	sgtu	a1,s9,a1
	j	.L420
.L421:
	sub	a5,s5,s1
	bgtu	s9,a5,.L445
.L422:
	bgtu	s4,s1,.L423
	slli	a6,s8,2
	sub	a5,s1,s4
	sgtu	s1,a6,a5
.L424:
	beq	s1,zero,.L426
	j	.L445
.L423:
	sub	s1,s4,s1
	sgtu	s1,s9,s1
	j	.L424
.L425:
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
.L426:
	bne	s1,s7,.L425
.L417:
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
.L441:
	li	s0,1
	j	.L417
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
	bne	a0,zero,.L451
.L453:
	li	a0,1
.L450:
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
.L451:
	lw	a1,20(sp)
	mv	a0,s0
	call	valid_i32
	beq	a0,zero,.L453
	lw	s5,20(sp)
	bne	s5,s6,.L453
	mv	a0,s3
	mv	a1,s4
	sw	s3,40(sp)
	sw	s4,44(sp)
	call	valid_i32
	beq	a0,zero,.L453
	bne	s5,s4,.L453
	li	a5,1
	bgtu	s2,a5,.L453
	slli	a5,s5,2
	bltu	s3,s1,.L454
	sub	a4,s3,s1
	sgtu	a4,a5,a4
.L455:
	li	a0,2
	bne	a4,zero,.L450
	sub	a4,s3,s0
	bgeu	s3,s0,.L480
	sub	a4,s0,s3
.L480:
	sgtu	a4,a5,a4
	li	a0,2
	bne	a4,zero,.L450
	li	a0,-2147483648
	li	a2,0
	addi	a0,a0,-1
	li	a6,-1
	j	.L464
.L454:
	sub	a4,s1,s3
	sltu	a4,a4,a5
	j	.L455
.L463:
	add	a4,s1,a2
	add	a3,s0,a2
	lw	a4,0(a4)
	lw	a3,0(a3)
	srai	a1,a4,31
	srai	a7,a3,31
	bne	s2,zero,.L458
	add	a3,a4,a3
	sltu	a4,a3,a4
	add	a1,a1,a7
	add	a1,a4,a1
.L459:
	bgt	a1,zero,.L466
	bne	a1,zero,.L470
	bgtu	a3,a0,.L466
.L470:
	blt	a1,a6,.L467
	bne	a1,a6,.L460
	li	a4,-2147483648
	bltu	a3,a4,.L467
.L460:
	add	a4,s3,a2
	sw	a3,0(a4)
	addi	a2,a2,4
.L464:
	bne	a5,a2,.L463
	li	a0,0
	j	.L450
.L458:
	sub	a3,a4,a3
	sgtu	a4,a3,a4
	sub	a1,a1,a7
	sub	a1,a1,a4
	j	.L459
.L466:
	mv	a3,a0
	j	.L460
.L467:
	li	a3,-2147483648
	j	.L460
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
	bne	a0,zero,.L482
.L484:
	li	a0,1
.L481:
	lw	ra,60(sp)
	lw	s0,56(sp)
	lw	s1,52(sp)
	lw	s2,48(sp)
	lw	s3,44(sp)
	lw	s4,40(sp)
	lw	s5,36(sp)
	addi	sp,sp,64
	jr	ra
.L482:
	mv	a0,s1
	mv	a1,s5
	sw	s1,24(sp)
	sw	s5,28(sp)
	call	valid_i32
	beq	a0,zero,.L484
	bne	s0,s5,.L484
	bgt	s3,s4,.L484
	slli	a1,s0,2
	sub	a5,s1,s2
	bgeu	s1,s2,.L499
	sub	a5,s2,s1
.L499:
	li	a0,2
	bgtu	a1,a5,.L481
	li	a5,0
.L486:
	bne	a1,a5,.L490
	li	a0,0
	j	.L481
.L490:
	add	a4,s2,a5
	lw	a3,0(a4)
	mv	a4,s3
	bgt	s3,a3,.L488
	mv	a4,s4
	ble	s4,a3,.L488
	mv	a4,a3
.L488:
	add	a3,s1,a5
	sw	a4,0(a3)
	addi	a5,a5,4
	j	.L486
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
	beq	a0,zero,.L509
	li	a0,1
	beq	s0,zero,.L500
	andi	a0,s0,3
	bne	a0,zero,.L509
	lw	a4,8(sp)
	lw	a6,12(sp)
	bltu	s0,a4,.L502
	slli	a5,a6,2
	sub	a3,s0,a4
	bgtu	a5,a3,.L511
.L514:
	li	a3,0
	li	a5,1
.L503:
	bgtu	a6,a5,.L506
	sw	a3,0(s0)
.L500:
	lw	ra,28(sp)
	lw	s0,24(sp)
	addi	sp,sp,32
	jr	ra
.L502:
	sub	a5,a4,s0
	li	a3,3
	bgtu	a5,a3,.L514
.L511:
	li	a0,2
	j	.L500
.L506:
	slli	a1,a5,2
	slli	a2,a3,2
	add	a1,a4,a1
	add	a2,a4,a2
	lw	a1,0(a1)
	lw	a2,0(a2)
	ble	a1,a2,.L505
	mv	a3,a5
.L505:
	addi	a5,a5,1
	j	.L503
.L509:
	li	a0,1
	j	.L500
	.size	fv_nn_argmax_i32, .-fv_nn_argmax_i32
	.ident	"GCC: (13.2.0-11ubuntu1+12) 13.2.0"
