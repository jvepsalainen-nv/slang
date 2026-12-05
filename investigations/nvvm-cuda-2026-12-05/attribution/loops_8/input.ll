; ModuleID = 'slang-direct-nvvm'
source_filename = "slang-direct-nvvm"
target datalayout = "e-p:64:64:64-i1:8:8-i8:8:8-i16:16:16-i32:32:32-i64:64:64-i128:128:128-f32:32:32-f64:64:64-v16:16:16-v32:32:32-v64:64:64-v128:128:128-n16:32:64"
target triple = "nvptx64-nvidia-cuda"

@SLANG_globalParams = addrspace(4) global { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } undef, align 8

define void @computeMain() {
entry:
  %0 = call i32 @__slang_nvvm_internal_0()
  %1 = call i32 @__slang_nvvm_internal_1()
  %2 = call i32 @__slang_nvvm_internal_2()
  %3 = insertelement <3 x i32> undef, i32 %0, i64 0
  %4 = insertelement <3 x i32> %3, i32 %1, i64 1
  %5 = insertelement <3 x i32> %4, i32 %2, i64 2
  %6 = call i32 @__slang_nvvm_internal_3()
  %7 = call i32 @__slang_nvvm_internal_4()
  %8 = call i32 @__slang_nvvm_internal_5()
  %9 = insertelement <3 x i32> undef, i32 %6, i64 0
  %10 = insertelement <3 x i32> %9, i32 %7, i64 1
  %11 = insertelement <3 x i32> %10, i32 %8, i64 2
  %12 = call i32 @__slang_nvvm_internal_6()
  %13 = call i32 @__slang_nvvm_internal_7()
  %14 = call i32 @__slang_nvvm_internal_8()
  %15 = insertelement <3 x i32> undef, i32 %12, i64 0
  %16 = insertelement <3 x i32> %15, i32 %13, i64 1
  %17 = insertelement <3 x i32> %16, i32 %14, i64 2
  %18 = mul <3 x i32> %11, %17
  %19 = add <3 x i32> %18, %5
  %20 = extractelement <3 x i32> %19, i32 0
  %21 = extractelement <3 x i32> %19, i32 1
  %22 = load { i32, i32 } addrspace(1)*, { i32, i32 } addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 2), align 8, !invariant.load !2
  %23 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %22, i32 0, i32 1
  %24 = load i32, i32 addrspace(1)* %23, align 4, !invariant.load !2
  %25 = mul i32 %21, %24
  %26 = add i32 %20, %25
  %27 = load { i32, i32 } addrspace(1)*, { i32, i32 } addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 2), align 8, !invariant.load !2
  %28 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %27, i32 0, i32 0
  %29 = load i32, i32 addrspace(1)* %28, align 4, !invariant.load !2
  %30 = icmp uge i32 %26, %29
  br i1 %30, label %block1, label %block2

block1:                                           ; preds = %entry
  ret void

block2:                                           ; preds = %entry
  %31 = load { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 } addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 0), align 8, !invariant.load !2
  %32 = extractvalue { float addrspace(1)*, i64 } %31, 0
  %33 = getelementptr float, float addrspace(1)* %32, i32 %26
  %34 = load float, float addrspace(1)* %33, align 4, !invariant.load !2
  %35 = urem i32 %26, 5
  %36 = add i32 4, %35
  br label %block3

block3:                                           ; preds = %block10, %block2
  %37 = phi float [ %40, %block10 ], [ %34, %block2 ]
  %38 = phi i32 [ %62, %block10 ], [ 0, %block2 ]
  %39 = icmp ult i32 %38, 8
  br i1 %39, label %block4, label %block11

block4:                                           ; preds = %block3
  br label %block5

block5:                                           ; preds = %block7, %block4
  %40 = phi float [ %60, %block7 ], [ %37, %block4 ]
  %41 = phi i32 [ %61, %block7 ], [ 0, %block4 ]
  %42 = icmp ult i32 %41, %36
  br i1 %42, label %block6, label %block8

block6:                                           ; preds = %block5
  %43 = mul i32 %38, 13
  %44 = add i32 %26, %43
  %45 = mul i32 %41, 7
  %46 = add i32 %44, %45
  %47 = load { i32, i32 } addrspace(1)*, { i32, i32 } addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 2), align 8, !invariant.load !2
  %48 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %47, i32 0, i32 0
  %49 = load i32, i32 addrspace(1)* %48, align 4, !invariant.load !2
  %50 = urem i32 %46, %49
  %51 = load { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 } addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 0), align 8, !invariant.load !2
  %52 = extractvalue { float addrspace(1)*, i64 } %51, 0
  %53 = getelementptr float, float addrspace(1)* %52, i32 %50
  %54 = load float, float addrspace(1)* %53, align 4, !invariant.load !2
  %55 = fmul float %40, 0x3FEF0A3D80000000
  %56 = fmul float %54, 0x3F947AE140000000
  %57 = fadd float %55, %56
  %58 = uitofp i32 %41 to float
  %59 = fmul float %58, 0x3F1A36E2E0000000
  %60 = fadd float %57, %59
  br label %block7

block7:                                           ; preds = %block6
  %61 = add i32 %41, 1
  br label %block5

block8:                                           ; preds = %block5
  br label %block9

block9:                                           ; preds = %block8
  br label %block10

block10:                                          ; preds = %block9
  %62 = add i32 %38, 1
  br label %block3

block11:                                          ; preds = %block3
  br label %block12

block12:                                          ; preds = %block11
  %63 = load { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 } addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 1), align 8, !invariant.load !2
  %64 = extractvalue { float addrspace(1)*, i64 } %63, 0
  %65 = getelementptr float, float addrspace(1)* %64, i32 %26
  store float %37, float addrspace(1)* %65, align 4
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

attributes #0 = { nounwind readnone }

!nvvmir.version = !{!0}
!nvvm.annotations = !{!1}

!0 = !{i32 2, i32 0}
!1 = !{void ()* @computeMain, !"kernel", i32 1}
!2 = !{}
