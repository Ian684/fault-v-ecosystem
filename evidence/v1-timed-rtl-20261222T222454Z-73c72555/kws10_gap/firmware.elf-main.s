	.file	"main.c"
	.option nopic
	.option norelax
	.attribute arch, "rv32i2p1"
	.attribute unaligned_access, 0
	.attribute stack_align, 16
	.text
	.section	.text.fv_native_read_block,"ax",@progbits
	.align	2
	.globl	fv_native_read_block
	.type	fv_native_read_block, @function
fv_native_read_block:
	lui	t4,%hi(crc)
	lui	a7,%hi(steps.0)
	li	a4,536870912
	add	a1,a0,a1
	addi	a4,a4,512
	addi	a7,a7,%lo(steps.0)
	li	a6,1
	li	t1,8
	li	t3,9
	lw	a2,%lo(crc)(t4)
	bne	a0,a1,.L51
	sw	a2,%lo(crc)(t4)
	li	a0,1
	ret
.L21:
	sw	t3,0(a4)
	li	a5,2047
.L3:
	lw	a3,4(a4)
	addi	t5,a4,4
	bgeu	a6,a3,.L5
.L50:
	sw	t1,0(a4)
.L6:
	lw	s2,0(t5)
	bltu	a6,s2,.L8
	sw	t3,0(a4)
.L9:
	lw	s1,0(t5)
	bgeu	a6,s1,.L10
	sw	t1,0(a4)
.L11:
	lw	s0,0(t5)
	bltu	a6,s0,.L12
	sw	t3,0(a4)
.L13:
	lw	t2,0(t5)
	bgeu	a6,t2,.L14
	sw	t1,0(a4)
.L15:
	lw	t0,0(t5)
	bltu	a6,t0,.L16
	sw	t3,0(a4)
.L17:
	lw	t6,0(t5)
	bgeu	a6,t6,.L18
	sw	t1,0(a4)
.L19:
	lw	s3,0(t5)
	bltu	a6,s3,.L20
	addi	a5,a3,-170
	slli	s3,s3,7
	add	a5,a5,s3
	slli	s2,s2,1
	add	a5,a5,s2
	slli	s1,s1,2
	add	a5,a5,s1
	slli	s0,s0,3
	add	a5,a5,s0
	slli	t2,t2,4
	add	a5,a5,t2
	slli	t0,t0,5
	add	a5,a5,t0
	slli	t6,t6,6
	add	a5,a5,t6
	xor	a2,a2,a5
	srli	a3,a2,4
	andi	a2,a2,15
	slli	a2,a2,2
	add	a2,a7,a2
	lw	a2,0(a2)
	addi	a0,a0,1
	xor	a3,a3,a2
	srli	a2,a3,4
	andi	a3,a3,15
	slli	a3,a3,2
	add	a3,a7,a3
	lw	a3,0(a3)
	sb	a5,-1(a0)
	xor	a2,a2,a3
	bne	a0,a1,.L21
	sw	a2,%lo(crc)(t4)
	li	a0,1
	j	.L1
.L5:
	addi	a5,a5,-1
	bne	a5,zero,.L3
.L7:
	li	a0,0
.L1:
	lw	s0,12(sp)
	lw	s1,8(sp)
	lw	s2,4(sp)
	lw	s3,0(sp)
	addi	sp,sp,16
	jr	ra
.L8:
	addi	a5,a5,-1
	bne	a5,zero,.L6
	j	.L7
.L10:
	addi	a5,a5,-1
	bne	a5,zero,.L9
	j	.L7
.L12:
	addi	a5,a5,-1
	bne	a5,zero,.L11
	j	.L7
.L14:
	addi	a5,a5,-1
	bne	a5,zero,.L13
	j	.L7
.L16:
	addi	a5,a5,-1
	bne	a5,zero,.L15
	j	.L7
.L18:
	addi	a5,a5,-1
	bne	a5,zero,.L17
	j	.L7
.L20:
	addi	a5,a5,-1
	bne	a5,zero,.L19
	j	.L7
.L51:
	sw	t3,0(a4)
	li	a5,2047
.L46:
	lw	a3,4(a4)
	addi	t5,a4,4
	bgeu	a6,a3,.L49
	addi	sp,sp,-16
	sw	s0,12(sp)
	sw	s1,8(sp)
	sw	s2,4(sp)
	sw	s3,0(sp)
	j	.L50
.L49:
	addi	a5,a5,-1
	bne	a5,zero,.L46
	li	a0,0
	ret
	.size	fv_native_read_block, .-fv_native_read_block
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
	beq	a0,zero,.L54
	lw	a4,%lo(crc)(s1)
	li	a5,1261436928
	addi	a5,a5,1836
	bne	a4,a5,.L54
	sw	s2,%lo(crc)(s1)
	li	a5,1
	li	s2,536870912
	li	a1,268505088
	sw	a5,512(s2)
	li	a4,10
	addi	a5,sp,4
	addi	a3,sp,8
	li	a2,1024
	addi	a1,a1,-1024
	li	a0,8192
	call	fv_native_run_stream
	sw	s0,512(s2)
	li	s0,3
	bne	a0,zero,.L54
	lw	a4,%lo(crc)(s1)
	li	a5,-1196527616
	addi	a5,a5,708
	bne	a4,a5,.L54
	li	a5,536870912
	addi	a4,sp,8
	addi	a5,a5,256
.L56:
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
	bne	a3,a4,.L56
	lw	a4,4(sp)
	li	a3,7
	li	s0,1
	sw	a4,0(a5)
	li	a4,536870912
	sw	a3,512(a4)
	li	a4,78
	sw	a4,0(a5)
.L54:
	lw	ra,60(sp)
	mv	a0,s0
	lw	s0,56(sp)
	lw	s1,52(sp)
	lw	s2,48(sp)
	addi	sp,sp,64
	jr	ra
	.size	main, .-main
	.section	.rodata.steps.0,"a"
	.align	2
	.type	steps.0, @object
	.size	steps.0, 64
steps.0:
	.word	0
	.word	498536548
	.word	997073096
	.word	651767980
	.word	1994146192
	.word	1802195444
	.word	1303535960
	.word	1342533948
	.word	-306674912
	.word	-267414716
	.word	-690576408
	.word	-882789492
	.word	-1687895376
	.word	-2032938284
	.word	-1609899400
	.word	-1111625188
	.section	.bss.crc,"aw",@nobits
	.align	2
	.type	crc, @object
	.size	crc, 4
crc:
	.zero	4
	.ident	"GCC: (13.2.0-11ubuntu1+12) 13.2.0"
