; ModuleID = 'slang-direct-nvvm'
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
  br label %block3

block3:                                           ; preds = %block5, %block2
  %31 = phi i32 [ %47, %block5 ], [ 0, %block2 ]
  %32 = icmp ult i32 %31, 48
  br i1 %32, label %block4, label %block6

block4:                                           ; preds = %block3
  %33 = getelementptr [48 x float], [48 x float]* %slangLocal, i32 0, i32 %31
  %34 = mul i32 %31, 17
  %35 = add i32 %26, %34
  %36 = load { i32, i32 } addrspace(1)*, { i32, i32 } addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 2), align 8, !invariant.load !2
  %37 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %36, i32 0, i32 0
  %38 = load i32, i32 addrspace(1)* %37, align 4, !invariant.load !2
  %39 = urem i32 %35, %38
  %40 = load { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 } addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 0), align 8, !invariant.load !2
  %41 = extractvalue { float addrspace(1)*, i64 } %40, 0
  %42 = getelementptr float, float addrspace(1)* %41, i32 %39
  %43 = load float, float addrspace(1)* %42, align 4, !invariant.load !2
  %44 = uitofp i32 %31 to float
  %45 = fmul float %44, 0x3F50624DE0000000
  %46 = fadd float %43, %45
  store float %46, float* %33, align 4
  br label %block5

block5:                                           ; preds = %block4
  %47 = add i32 %31, 1
  br label %block3, !llvm.loop !10

block6:                                           ; preds = %block3
  br label %block7

block7:                                           ; preds = %block6
  br label %block8

block8:                                           ; preds = %block10, %block7
  %48 = phi i32 [ %64, %block10 ], [ 0, %block7 ]
  %49 = phi float [ %63, %block10 ], [ 0.000000e+00, %block7 ]
  %50 = icmp ult i32 %48, 96
  br i1 %50, label %block9, label %block11

block9:                                           ; preds = %block8
  %51 = mul i32 %48, 7
  %52 = add i32 %26, %51
  %53 = urem i32 %52, 48
  %54 = add i32 %53, 3
  %55 = urem i32 %54, 48
  %56 = getelementptr [48 x float], [48 x float]* %slangLocal, i32 0, i32 %53
  %57 = load float, float* %56, align 4
  %58 = fmul float %57, 0x3FED1EB860000000
  %59 = getelementptr [48 x float], [48 x float]* %slangLocal, i32 0, i32 %55
  %60 = load float, float* %59, align 4
  %61 = fmul float %60, 0x3FB1EB8520000000
  %62 = fadd float %58, %61
  store float %62, float* %56, align 4
  %63 = fadd float %49, %62
  br label %block10

block10:                                          ; preds = %block9
  %64 = add i32 %48, 1
  br label %block8, !llvm.loop !11

block11:                                          ; preds = %block8
  br label %block12

block12:                                          ; preds = %block11
  %65 = load { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 } addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i32 0, i32 1), align 8, !invariant.load !2
  %66 = extractvalue { float addrspace(1)*, i64 } %65, 0
  %67 = getelementptr float, float addrspace(1)* %66, i32 %26
  %68 = fdiv float %49, 9.600000e+01
  store float %68, float addrspace(1)* %67, align 4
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

!10 = distinct !{!10, !20}

!11 = distinct !{!11, !20}

!20 = !{!"llvm.loop.unroll.disable"}
