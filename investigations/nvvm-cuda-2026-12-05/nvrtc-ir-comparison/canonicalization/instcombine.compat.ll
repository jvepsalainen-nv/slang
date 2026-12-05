; ModuleID = 'C:\Users\jvepsalainen\github\jvepsalainen-nv\slang-nvvm-comparison\build\investigation\attribution\registers_48\input.ll'
source_filename = "slang-direct-nvvm"
target datalayout = "e-p:64:64:64-i1:8:8-i8:8:8-i16:16:16-i32:32:32-i64:64:64-i128:128:128-f32:32:32-f64:64:64-v16:16:16-v32:32:32-v64:64:64-v128:128:128-n16:32:64"
target triple = "nvptx64-nvidia-cuda"

@SLANG_globalParams = addrspace(4) global { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } undef, align 8

define void @computeMain() {
entry:
  %slangLocal = alloca [48 x float], align 4
  %0 = call i32 @__slang_nvvm_internal_0()
  %1 = call i32 @__slang_nvvm_internal_1()
  %2 = call i32 @__slang_nvvm_internal_2()
  %3 = insertelement <3 x i32> undef, i32 %0, i64 0
  %4 = insertelement <3 x i32> %3, i32 %1, i64 1
  %5 = call i32 @__slang_nvvm_internal_3()
  %6 = call i32 @__slang_nvvm_internal_4()
  %7 = call i32 @__slang_nvvm_internal_5()
  %8 = insertelement <3 x i32> undef, i32 %5, i64 0
  %9 = insertelement <3 x i32> %8, i32 %6, i64 1
  %10 = call i32 @__slang_nvvm_internal_6()
  %11 = call i32 @__slang_nvvm_internal_7()
  %12 = call i32 @__slang_nvvm_internal_8()
  %13 = insertelement <3 x i32> undef, i32 %10, i64 0
  %14 = insertelement <3 x i32> %13, i32 %11, i64 1
  %15 = mul <3 x i32> %9, %14
  %16 = add <3 x i32> %15, %4
  %17 = extractelement <3 x i32> %16, i64 0
  %18 = extractelement <3 x i32> %16, i64 1
  %19 = load { i32, i32 } addrspace(1)*, { i32, i32 } addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i64 0, i32 2), align 8, !invariant.load !2
  %20 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %19, i64 0, i32 1
  %21 = load i32, i32 addrspace(1)* %20, align 4, !invariant.load !2
  %22 = mul i32 %18, %21
  %23 = add i32 %17, %22
  %24 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %19, i64 0, i32 0
  %25 = load i32, i32 addrspace(1)* %24, align 4, !invariant.load !2
  %.not = icmp ult i32 %23, %25
  br i1 %.not, label %block2, label %block1

block1:                                           ; preds = %entry
  ret void

block2:                                           ; preds = %entry
  br label %block3

block3:                                           ; preds = %block5, %block2
  %26 = phi i32 [ %42, %block5 ], [ 0, %block2 ]
  %27 = icmp ult i32 %26, 48
  br i1 %27, label %block4, label %block6

block4:                                           ; preds = %block3
  %28 = sext i32 %26 to i64
  %29 = getelementptr [48 x float], [48 x float]* %slangLocal, i64 0, i64 %28
  %30 = mul i32 %26, 17
  %31 = add i32 %23, %30
  %32 = load { i32, i32 } addrspace(1)*, { i32, i32 } addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i64 0, i32 2), align 8, !invariant.load !2
  %33 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %32, i64 0, i32 0
  %34 = load i32, i32 addrspace(1)* %33, align 4, !invariant.load !2
  %35 = urem i32 %31, %34
  %.unpack2 = load float addrspace(1)*, float addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i64 0, i32 0, i32 0), align 8
  %36 = sext i32 %35 to i64
  %37 = getelementptr float, float addrspace(1)* %.unpack2, i64 %36
  %38 = load float, float addrspace(1)* %37, align 4, !invariant.load !2
  %39 = uitofp i32 %26 to float
  %40 = fmul float %39, 0x3F50624DE0000000
  %41 = fadd float %38, %40
  store float %41, float* %29, align 4
  br label %block5

block5:                                           ; preds = %block4
  %42 = add i32 %26, 1
  br label %block3

block6:                                           ; preds = %block3
  br label %block7

block7:                                           ; preds = %block6
  br label %block8

block8:                                           ; preds = %block10, %block7
  %43 = phi i32 [ %61, %block10 ], [ 0, %block7 ]
  %44 = phi float [ %60, %block10 ], [ 0.000000e+00, %block7 ]
  %45 = icmp ult i32 %43, 96
  br i1 %45, label %block9, label %block11

block9:                                           ; preds = %block8
  %46 = mul i32 %43, 7
  %47 = add i32 %23, %46
  %48 = urem i32 %47, 48
  %49 = add nuw nsw i32 %48, 3
  %50 = urem i32 %49, 48
  %51 = zext i32 %48 to i64
  %52 = getelementptr [48 x float], [48 x float]* %slangLocal, i64 0, i64 %51
  %53 = load float, float* %52, align 4
  %54 = fmul float %53, 0x3FED1EB860000000
  %55 = zext i32 %50 to i64
  %56 = getelementptr [48 x float], [48 x float]* %slangLocal, i64 0, i64 %55
  %57 = load float, float* %56, align 4
  %58 = fmul float %57, 0x3FB1EB8520000000
  %59 = fadd float %54, %58
  store float %59, float* %52, align 4
  br label %block10

block10:                                          ; preds = %block9
  %60 = fadd float %44, %59
  %61 = add i32 %43, 1
  br label %block8

block11:                                          ; preds = %block8
  br label %block12

block12:                                          ; preds = %block11
  %.unpack = load float addrspace(1)*, float addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i64 0, i32 1, i32 0), align 8
  %62 = sext i32 %23 to i64
  %63 = getelementptr float, float addrspace(1)* %.unpack, i64 %62
  %64 = fdiv float %44, 9.600000e+01
  store float %64, float addrspace(1)* %63, align 4
  ret void
}

define internal i32 @__slang_nvvm_internal_0() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  ret i32 %0
}

define internal i32 @__slang_nvvm_internal_1() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.tid.y()
  ret i32 %0
}

define internal i32 @__slang_nvvm_internal_2() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.tid.z()
  ret i32 %0
}

define internal i32 @__slang_nvvm_internal_3() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  ret i32 %0
}

define internal i32 @__slang_nvvm_internal_4() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.y()
  ret i32 %0
}

define internal i32 @__slang_nvvm_internal_5() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.z()
  ret i32 %0
}

define internal i32 @__slang_nvvm_internal_6() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
  ret i32 %0
}

define internal i32 @__slang_nvvm_internal_7() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ntid.y()
  ret i32 %0
}

define internal i32 @__slang_nvvm_internal_8() {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ntid.z()
  ret i32 %0
}

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x() #0

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.tid.y() #0

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.tid.z() #0

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x() #0

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.y() #0

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.z() #0

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.x() #0

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.y() #0

; Function Attrs: nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.z() #0

attributes #0 = { nounwind readnone speculatable }

!nvvmir.version = !{!0}
!nvvm.annotations = !{!1}

!0 = !{i32 2, i32 0}
!1 = !{void ()* @computeMain, !"kernel", i32 1}
!2 = !{}
