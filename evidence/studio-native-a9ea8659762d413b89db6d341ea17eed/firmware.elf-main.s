	.file	"main.c"
	.option nopic
	.option norelax
	.attribute arch, "rv32i2p1"
	.attribute unaligned_access, 0
	.attribute stack_align, 16
	.text
	.section	.text.read_byte,"ax",@progbits
	.align	2
	.type	read_byte, @function
read_byte:
	li	a1,536870912
	li	a6,536870912
	li	a4,0
	li	a5,0
	lui	a2,%hi(phase)
	addi	a1,a1,512
	addi	a6,a6,516
	li	t1,8
.L4:
	lw	a3,%lo(phase)(a2)
	li	a7,257
	xori	a3,a3,1
	sw	a3,%lo(phase)(a2)
	ori	a3,a3,8
	sw	a3,0(a1)
	lw	t3,%lo(phase)(a2)
.L3:
	addi	a7,a7,-1
	beq	a7,zero,.L7
	lw	a3,0(a6)
	srli	t4,a3,1
	bne	t4,t3,.L3
	andi	a3,a3,1
	sll	a3,a3,a4
	addi	a4,a4,1
	or	a5,a5,a3
	bne	a4,t1,.L4
	lui	a2,%hi(crc)
	lw	a3,%lo(crc)(a2)
	sb	a5,0(a0)
	xor	a5,a5,a3
	li	a3,-306675712
	addi	a3,a3,800
.L6:
	srli	a1,a5,1
	andi	a5,a5,1
	beq	a5,zero,.L5
	mv	a5,a3
.L5:
	addi	a4,a4,-1
	xor	a5,a1,a5
	bne	a4,zero,.L6
	sw	a5,%lo(crc)(a2)
	li	a0,1
	ret
.L7:
	li	a0,0
	ret
	.size	read_byte, .-read_byte
	.section	.text.fv_native_read_block,"ax",@progbits
	.align	2
	.globl	fv_native_read_block
	.type	fv_native_read_block, @function
fv_native_read_block:
	addi	sp,sp,-16
	sw	s0,8(sp)
	sw	s1,4(sp)
	sw	ra,12(sp)
	mv	s0,a0
	add	s1,a0,a1
.L15:
	bne	s0,s1,.L17
	li	a0,1
	j	.L14
.L17:
	mv	a0,s0
	call	read_byte
	addi	s0,s0,1
	bne	a0,zero,.L15
.L14:
	lw	ra,12(sp)
	lw	s0,8(sp)
	lw	s1,4(sp)
	addi	sp,sp,16
	jr	ra
	.size	fv_native_read_block, .-fv_native_read_block
	.section	.text.fv_native_read_sample,"ax",@progbits
	.align	2
	.globl	fv_native_read_sample
	.type	fv_native_read_sample, @function
fv_native_read_sample:
	tail	read_byte
	.size	fv_native_read_sample, .-fv_native_read_sample
	.section	.text.startup.main,"ax",@progbits
	.align	2
	.globl	main
	.type	main, @function
main:
	addi	sp,sp,-64
	sw	s1,52(sp)
	sw	s2,48(sp)
	lui	s1,%hi(crc)
	li	s2,-1
	sw	s0,56(sp)
	sw	ra,60(sp)
	sw	s2,%lo(crc)(s1)
	call	fv_native_load_parameters
	li	s0,2
	beq	a0,zero,.L23
	lw	a4,%lo(crc)(s1)
	li	a5,2041991168
	addi	a5,a5,-104
	bne	a4,a5,.L23
	sw	s2,%lo(crc)(s1)
	li	a5,1
	li	s2,536870912
	li	a1,268505088
	sw	a5,512(s2)
	li	a4,10
	addi	a5,sp,4
	addi	a3,sp,8
	li	a2,864
	addi	a1,a1,-1024
	li	a0,8192
	call	fv_native_run_stream
	sw	s0,512(s2)
	li	s0,3
	bne	a0,zero,.L23
	lw	a4,%lo(crc)(s1)
	li	a5,-1196527616
	addi	a5,a5,708
	bne	a4,a5,.L23
	li	a5,536870912
	addi	a4,sp,8
	addi	a5,a5,256
.L25:
	lw	a3,0(a4)
	addi	a4,a4,4
	andi	a2,a3,255
	sw	a2,0(a5)
	srli	a2,a3,8
	andi	a2,a2,255
	sw	a2,0(a5)
	srli	a2,a3,16
	andi	a2,a2,255
	srli	a3,a3,24
	sw	a2,0(a5)
	sw	a3,0(a5)
	addi	a3,sp,48
	bne	a3,a4,.L25
	lw	a4,4(sp)
	li	a3,7
	li	s0,1
	sw	a4,0(a5)
	li	a4,536870912
	sw	a3,512(a4)
	li	a4,78
	sw	a4,0(a5)
.L23:
	lw	ra,60(sp)
	mv	a0,s0
	lw	s0,56(sp)
	lw	s1,52(sp)
	lw	s2,48(sp)
	addi	sp,sp,64
	jr	ra
	.size	main, .-main
	.section	.bss.crc,"aw",@nobits
	.align	2
	.type	crc, @object
	.size	crc, 4
crc:
	.zero	4
	.section	.bss.phase,"aw",@nobits
	.align	2
	.type	phase, @object
	.size	phase, 4
phase:
	.zero	4
	.ident	"GCC: (13.2.0-11ubuntu1+12) 13.2.0"
